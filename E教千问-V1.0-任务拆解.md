# E 教千问 · V1.0 详细任务拆解

> 配套文档：《E教千问-需求分析文档-v0.2.md》
> 本文只覆盖 **V1.0 范围**，任务按依赖关系分批次组织，**不含工期**（待排期会结合人力确定）。
> 技术栈假设：业务后端 Java 17 + Spring Boot 3；AI 服务 Python 3.11 + FastAPI + LangGraph；MySQL 8 + Redis + 对象存储 + MQ；前端 Vue 3 + TypeScript。若实际栈不同，任务拆分与接口契约不变。

---

## 1. V1.0 范围

### 1.1 本版做什么

| 域 | 范围 | 对应 PRD |
|---|---|---|
| 题目（TQB） | 题目 CRUD、随机抽题去重、答案核对、Excel/Word 导出、批量导入查重、AI 出题、AI 审题、AI 解析、AI 阅题 | 6.1.1–6.1.3 |
| 考试（EXM） | 试卷管理、组卷、考试与作答、AI 阅卷、AI 评考、基础试卷结构校验 | 6.2.1–6.2.2 |
| 智教小E（XOE） | 四意图对话、流式输出、双通道敏感校验、会话记忆（基础版） | 6.3.1–6.3.2 |
| 平台底座（PLT） | AI 网关、基础检索、评估回归、可观测、缓存、权限审计 | 6.6 中 P0 项 |
| 数据 | 单学科知识点标签初始化、造数、向量库 | 5.1、12 |

### 1.2 本版不做（避免范围蔓延）

- 题目画像与三级熔断、智能干预（V1.5）
- 知识图谱归因、多维归因引擎、子图/拓扑/熵（V1.5）
- 完整记忆网络、置信度体系、HITL 熔断（V1.5）
- 教务模块、家校模块、成长画像与预警（V2）
- 意图识别 BERT 微调（V1 用 few-shot + 规则，V1.5 再微调）
- OCR 手写识别（外挂，不进主链路）

### 1.3 完成定义（DoD）

一个任务算完成，必须同时满足：

1. 代码合并主干，CI 通过（构建 + 单测 + 静态检查）。
2. 接口有 OpenAPI 文档，字段与本文一致。
3. 有对应单测/契约测试，覆盖率不低于团队基线。
4. 关联 PRD 的 AC 条款有可执行的验收用例。
5. 打点上报（trace_id、耗时、token/成本）已接入。
6. 前端有 loading / 空态 / 错误态三种状态。

---

## 2. 总体任务地图

```
B1 地基
 ├─ 工程骨架、多租户、统一响应
 ├─ 表结构落地、造数
 └─ CI / 监控 / 存储
        │
B2 题库  ────────────────┐
 ├─ 题目 CRUD / 抽题 / 导入导出
 ├─ AI 出题 / 审题 / 解析 / 阅题
 └─ 题库前端
        │                 │
B3 考试  ◄────────────────┘
 ├─ 试卷 / 组卷 / 考试
 ├─ 阅卷 / 评考
 └─ 考试前端
        │
B4 小E
 ├─ 会话 / 流式 / 双通道校验
 ├─ 记忆基础版
 └─ 对话前端
        │
B5 收口
 ├─ 缓存、看板、审计
 └─ 安全 / 性能 / UAT
```

**关键路径**：B1 → B2（AI 出题/审题）→ B3（阅卷依赖判题能力）→ B4（小E 复用判题与出题）→ B5。

---

## 3. 数据模型设计

### 3.1 ER 关系

```
tenant 1─n user
user   1─n question (created_by)

question 1─n question_option
question n─n knowledge_point  (question_knowledge)

paper 1─n paper_question n─1 question
exam  n─1 paper
exam  1─n exam_student n─1 user
exam  1─n answer_record n─1 question

question 1─1 question_stats        (派生，按周期重算)
conversation 1─n message
user 1─n memory_unit
ai_task 独立（按 biz_type + biz_id 关联业务）
```

### 3.2 核心表 DDL

```sql
-- 题目主表
CREATE TABLE question (
  id               BIGINT PRIMARY KEY AUTO_INCREMENT,
  tenant_id        BIGINT       NOT NULL,
  stem             TEXT         NOT NULL COMMENT '题干（含公式 LaTeX）',
  answer           TEXT         NOT NULL COMMENT '标准答案',
  analysis         MEDIUMTEXT   NULL     COMMENT '解析',
  grade_code       VARCHAR(16)  NOT NULL,
  subject_code     VARCHAR(16)  NOT NULL,
  type_code        VARCHAR(16)  NOT NULL COMMENT 'SINGLE/MULTI/JUDGE/FILL/SHORT/CALC',
  difficulty       DECIMAL(3,2) NOT NULL DEFAULT 0.50 COMMENT '难度系数 0-1',
  source           VARCHAR(16)  NOT NULL COMMENT 'AI/MANUAL/IMPORT',
  src_file_id      BIGINT       NULL     COMMENT '教案或导入文件',
  quality_status   VARCHAR(16)  NOT NULL DEFAULT 'PENDING' COMMENT 'PENDING/PASS/LOW/REVIEWING',
  lifecycle_status VARCHAR(16)  NOT NULL DEFAULT 'DRAFT'   COMMENT 'DRAFT/ACTIVE/WATCH/INTERVENE/FUSED/DISABLED',
  created_by       BIGINT       NULL,
  created_at       DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at       DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  deleted          TINYINT      NOT NULL DEFAULT 0,
  KEY idx_q_filter (tenant_id, subject_code, type_code, difficulty, deleted),
  KEY idx_q_grade  (tenant_id, grade_code, deleted),
  KEY idx_q_life   (tenant_id, lifecycle_status, deleted)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 选项表
CREATE TABLE question_option (
  id          BIGINT PRIMARY KEY AUTO_INCREMENT,
  question_id BIGINT      NOT NULL,
  opt_key     VARCHAR(8)  NOT NULL COMMENT 'A/B/C/D',
  content     TEXT        NOT NULL,
  is_correct  TINYINT     NOT NULL DEFAULT 0,
  sort_no     INT         NOT NULL DEFAULT 0,
  UNIQUE KEY uk_q_opt (question_id, opt_key)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 知识点（V1 单学科初始化，预留多学科）
CREATE TABLE knowledge_point (
  id          BIGINT PRIMARY KEY AUTO_INCREMENT,
  tenant_id   BIGINT      NOT NULL,
  code        VARCHAR(64) NOT NULL COMMENT '如 MATH-GEO-SPACE-VECTOR',
  name        VARCHAR(128) NOT NULL,
  subject_code VARCHAR(16) NOT NULL,
  parent_id   BIGINT      NULL,
  level       TINYINT     NOT NULL DEFAULT 1,
  is_atomic   TINYINT     NOT NULL DEFAULT 0,
  deleted     TINYINT     NOT NULL DEFAULT 0,
  UNIQUE KEY uk_kp_code (tenant_id, code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 题目-知识点
CREATE TABLE question_knowledge (
  id          BIGINT PRIMARY KEY AUTO_INCREMENT,
  question_id BIGINT       NOT NULL,
  kp_id       BIGINT       NOT NULL,
  weight      DECIMAL(3,2) NOT NULL DEFAULT 1.00,
  UNIQUE KEY uk_q_kp (question_id, kp_id),
  KEY idx_kp (kp_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 试卷
CREATE TABLE paper (
  id          BIGINT PRIMARY KEY AUTO_INCREMENT,
  tenant_id   BIGINT       NOT NULL,
  name         VARCHAR(128) NOT NULL,
  description  VARCHAR(512) NULL,
  grade_code   VARCHAR(16)  NOT NULL,
  subject_code VARCHAR(16)  NOT NULL,
  total_score  DECIMAL(6,1) NOT NULL DEFAULT 0,
  status       VARCHAR(16)  NOT NULL DEFAULT 'DRAFT' COMMENT 'DRAFT/PUBLISHED/ARCHIVED',
  created_by   BIGINT       NULL,
  created_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  deleted      TINYINT      NOT NULL DEFAULT 0,
  KEY idx_paper (tenant_id, subject_code, grade_code, deleted)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 试卷题目（保留题目快照，保证历史可复现）
CREATE TABLE paper_question (
  id           BIGINT PRIMARY KEY AUTO_INCREMENT,
  paper_id     BIGINT       NOT NULL,
  question_id  BIGINT       NOT NULL,
  score        DECIMAL(5,1) NOT NULL,
  sort_no      INT          NOT NULL,
  snapshot     JSON         NOT NULL COMMENT '出卷时的题干/答案/选项快照',
  UNIQUE KEY uk_paper_sort (paper_id, sort_no)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 考试
CREATE TABLE exam (
  id         BIGINT PRIMARY KEY AUTO_INCREMENT,
  tenant_id  BIGINT      NOT NULL,
  paper_id   BIGINT      NOT NULL,
  name       VARCHAR(128) NOT NULL,
  start_at   DATETIME    NULL,
  end_at     DATETIME    NULL,
  status     VARCHAR(16) NOT NULL DEFAULT 'CREATED' COMMENT 'CREATED/ONGOING/FINISHED/GRADED',
  created_by BIGINT      NULL,
  deleted    TINYINT     NOT NULL DEFAULT 0,
  KEY idx_exam (tenant_id, status, deleted)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 答题记录（全域学情数据底座）
CREATE TABLE answer_record (
  id           BIGINT PRIMARY KEY AUTO_INCREMENT,
  tenant_id    BIGINT      NOT NULL,
  exam_id      BIGINT      NULL,
  question_id  BIGINT      NOT NULL,
  student_id   BIGINT      NOT NULL,
  user_answer  TEXT        NULL,
  is_correct   TINYINT     NULL COMMENT '客观题判分；主观题由阅卷写入',
  score        DECIMAL(5,1) NULL,
  duration_ms  INT         NULL COMMENT '作答时长',
  change_cnt   INT         NOT NULL DEFAULT 0 COMMENT '改答次数',
  hint_clicked TINYINT     NOT NULL DEFAULT 0,
  submit_at    DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_ar_student (tenant_id, student_id, submit_at),
  KEY idx_ar_question (tenant_id, question_id, submit_at),
  KEY idx_ar_exam (exam_id, student_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- AI 异步任务（出题/审题/阅题/阅卷/解析补全）
CREATE TABLE ai_task (
  id          BIGINT PRIMARY KEY AUTO_INCREMENT,
  tenant_id   BIGINT      NOT NULL,
  biz_type    VARCHAR(32) NOT NULL COMMENT 'GEN_QUESTION/REVIEW/ANALYSIS/GRADE/PARSE_IMPORT',
  biz_id      BIGINT      NULL,
  biz_key     VARCHAR(128) NULL COMMENT '幂等键',
  status      VARCHAR(16) NOT NULL DEFAULT 'PENDING' COMMENT 'PENDING/RUNNING/SUCCESS/FAILED/CANCELED',
  request     JSON        NULL,
  response    JSON        NULL,
  error_msg   VARCHAR(1024) NULL,
  retry_count INT         NOT NULL DEFAULT 0,
  trace_id    VARCHAR(64) NULL,
  created_at  DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at  DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uk_biz_key (tenant_id, biz_key),
  KEY idx_task_poll (status, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 会话与消息
CREATE TABLE conversation (
  id         BIGINT PRIMARY KEY AUTO_INCREMENT,
  tenant_id  BIGINT      NOT NULL,
  user_id    BIGINT      NOT NULL,
  title      VARCHAR(128) NULL,
  last_intent VARCHAR(16) NULL,
  status     VARCHAR(16) NOT NULL DEFAULT 'OPEN',
  created_at DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  KEY idx_conv_user (tenant_id, user_id, updated_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE message (
  id              BIGINT PRIMARY KEY AUTO_INCREMENT,
  conversation_id BIGINT      NOT NULL,
  role            VARCHAR(16) NOT NULL COMMENT 'user/assistant/system',
  content         MEDIUMTEXT  NOT NULL,
  intent          VARCHAR(16) NULL,
  tokens_in       INT         NULL,
  tokens_out      INT         NULL,
  latency_ms      INT         NULL,
  trace_id        VARCHAR(64) NULL,
  created_at      DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_msg_conv (conversation_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 记忆单元（V1 基础版，字段与 v1.5 对齐，先落地不启用高级策略）
CREATE TABLE memory_unit (
  id          BIGINT PRIMARY KEY AUTO_INCREMENT,
  tenant_id   BIGINT      NOT NULL,
  user_id     BIGINT      NOT NULL,
  content     TEXT        NOT NULL,
  event_time  DATETIME    NULL COMMENT '发生时间',
  record_time DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
  valence     VARCHAR(8)  NULL COMMENT 'POS/NEG/NEUTRAL',
  arousal     VARCHAR(8)  NULL COMMENT 'HIGH/CALM',
  modality    VARCHAR(16) NULL COMMENT 'OPINION/FACT/INTENT',
  polarity    VARCHAR(16) NULL COMMENT 'ASSERT/DENY/UNCERTAIN',
  confidence  DECIMAL(3,2) NOT NULL DEFAULT 0.50,
  source      VARCHAR(16) NOT NULL DEFAULT 'DIALOG',
  status      VARCHAR(16) NOT NULL DEFAULT 'ACTIVE' COMMENT 'ACTIVE/ARCHIVED/DELETED',
  KEY idx_mem_user (tenant_id, user_id, status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

> 另需：`file_object`（上传文件）、`audit_log`（审计）、`prompt_template`（版本化 prompt）、`question_stats`（画像派生表，V1 只落字段不启用干预）、`sys_user` / `sys_role` / `tenant`。

### 3.3 题目状态机

```
DRAFT ──提交审题──► PENDING ──通过──► ACTIVE
  ▲                   │                 │
  │                   └──低质──► LOW ───┤（可修改后重审）
  └─────────────────────────────────────┘
ACTIVE ──数据异常──► WATCH ──AI修正──► INTERVENE ──不达标──► FUSED
FUSED ──人工审核通过──► ACTIVE；多次不达标──► DISABLED（逻辑删除）
```

V1 只实现 `DRAFT → PENDING → ACTIVE / LOW`；`WATCH / INTERVENE / FUSED` 字段预留，V1.5 启用。

---

## 4. 接口设计

### 4.1 通用约定

**响应体**

```json
{ "code": 0, "message": "ok", "data": {}, "trace_id": "8f2c..." }
```

**分页**

```json
{ "list": [], "page": 1, "page_size": 20, "total": 0 }
```

**错误码**

| 码 | 含义 |
|---|---|
| 0 | 成功 |
| 40001 | 参数校验失败 |
| 40100 | 未登录 |
| 40300 | 无权限 / 跨租户 |
| 40400 | 资源不存在 |
| 40900 | 状态冲突（如重复提交） |
| 42900 | 触发配额/限流 |
| 50001 | 模型调用失败 |
| 50002 | 结构化解析失败 |
| 50003 | 内容安全拦截 |

**约定**：鉴权 `Authorization: Bearer <JWT>`；租户由 JWT 内 `tenant_id` 注入，**禁止**从请求参数取；所有写接口支持 `Idempotency-Key` 头。

### 4.2 题目域

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/v1/questions` | 新建题目（人工） |
| PUT | `/api/v1/questions/{id}` | 编辑题目 |
| DELETE | `/api/v1/questions/{id}` | 逻辑删除 |
| GET | `/api/v1/questions` | 分页条件查询 |
| GET | `/api/v1/questions/{id}` | 详情（含选项/知识点/解析） |
| GET | `/api/v1/questions/random` | 随机抽题（支持排除已回答） |
| POST | `/api/v1/questions/{id}/check-answer` | 答案核对 |
| POST | `/api/v1/questions/generate` | AI 出题（同步/异步） |
| POST | `/api/v1/questions/{id}/review` | AI 审题 |
| POST | `/api/v1/questions/{id}/analysis` | 生成解析 |
| POST | `/api/v1/questions/{id}/answer-analysis` | AI 阅题（作答分析） |
| POST | `/api/v1/questions/import` | Excel/文件/文本导入 |
| GET | `/api/v1/questions/export` | 导出 Excel / Word |
| POST | `/api/v1/questions/batch/parse-analysis` | 批量补解析（管理员） |

**随机抽题**

```
GET /api/v1/questions/random?subject=MATH&grade=C2&type=SINGLE&kpIds=1,2&excludeIds=11,12&sessionId=abc
→ { "code":0, "data": { "question": { "id": 13, "stem": "...", "options": [...] } } }
```

**AI 出题**

```json
POST /api/v1/questions/generate
{
  "mode": "PARAM",              // PARAM | FILE
  "fileId": null,               // mode=FILE 时必填
  "grade": "C2",
  "subject": "MATH",
  "type": "SINGLE",
  "difficulty": 0.55,
  "kpIds": [3, 7],
  "count": 5,
  "async": true
}
→ { "code":0, "data": { "taskId": 9001 } }   // 异步
   { "code":0, "data": { "questions": [...] } } // 同步
```

**答案核对**

```json
POST /api/v1/questions/13/check-answer
{ "answer": "B", "durationMs": 42000, "changeCnt": 1 }
→ { "code":0, "data": { "correct": true, "explain": "选B。因为…" } }
```

### 4.3 考试域

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/v1/papers` | 创建试卷 |
| GET | `/api/v1/papers/{id}` | 试卷详情（含题目快照） |
| PUT | `/api/v1/papers/{id}/questions` | 设置题目与分值、排序 |
| POST | `/api/v1/papers/{id}/validate` | 结构校验（覆盖/梯度/重复） |
| POST | `/api/v1/papers/{id}/export` | 导出 Word |
| POST | `/api/v1/exams` | 创建考试 |
| GET | `/api/v1/exams/{id}/paper` | 学生取卷（脱敏，无答案） |
| POST | `/api/v1/exams/{id}/submit` | 提交答卷 |
| POST | `/api/v1/exams/{id}/grade` | 触发阅卷 |
| GET | `/api/v1/exams/{id}/grade/tasks` | 阅卷任务进度 |
| GET | `/api/v1/exams/{id}/review-queue` | 低置信复核队列 |
| PUT | `/api/v1/exams/{id}/answers/{answerId}/score` | 教师改分 |
| GET | `/api/v1/exams/{id}/report` | 评考报告 |

**阅卷结果单项**

```json
{
  "answerId": 501,
  "questionId": 13,
  "score": 4.5,
  "maxScore": 5,
  "confidence": 0.58,
  "needsHuman": true,
  "rubric": [
    { "item": "思路正确", "score": 2, "max": 2, "reason": "…" },
    { "item": "计算准确", "score": 2.5, "max": 3, "reason": "…" }
  ]
}
```

### 4.4 小E 域

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/v1/xoe/chat` | 非流式对话 |
| POST | `/api/v1/xoe/chat/stream` | 流式对话（SSE） |
| GET | `/api/v1/xoe/conversations` | 会话列表 |
| GET | `/api/v1/xoe/conversations/{id}/messages` | 消息历史 |
| GET | `/api/v1/xoe/suggest` | 输入联想 |
| GET | `/api/v1/xoe/follow-ups` | 追问推荐 |
| GET | `/api/v1/xoe/daily-report` | 日报 |

**流式事件协议（SSE）**

```
event: meta      data: {"conversationId":1,"traceId":"..."}
event: intent    data: {"intent":"SOLVE","confidence":0.93}
event: thinking  data: {"delta":"先判断题目类型…"}
event: token     data: {"delta":"这道"}
event: done      data: {"messageId":88,"usage":{"in":320,"out":180}}
event: blocked   data: {"reason":"CONTENT_RISK"}   // 安全拦截，终止
```

前端按 `event` 分发；`blocked` 后不得再渲染 token。

### 4.5 文件与任务

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/v1/files` | 上传（教案/Excel/图片），返回 fileId |
| GET | `/api/v1/files/{id}` | 下载 / 预览 |
| GET | `/api/v1/tasks/{id}` | 查询异步任务结果 |
| POST | `/api/v1/tasks/{id}/retry` | 重试 |

---

## 5. 任务清单

> 责任角色：BE 后端、FE 前端、AI 算法、DA 数据、QA 测试。
> 「验收」列指向 PRD 的 AC 编号或可测标准。

### 5.1 地基（B1）

| ID | 任务 | 产出 | 依赖 | 责任 | 验收 |
|---|---|---|---|---|---|
| B1-01 | 工程骨架与多租户 | Spring Boot 工程、租户拦截器、统一响应与异常 | — | BE | 跨租户请求 100% 拒绝 |
| B1-02 | 表结构与迁移脚本 | Flyway 脚本、索引、字典数据 | B1-01 | DA | 空库可一键初始化 |
| B1-03 | 权限与审计 | JWT + RBAC、审计日志表 | B1-01 | BE | 越权 100% 记录 |
| B1-04 | 基础设施接入 | Redis、MQ、对象存储、配置中心 | B1-01 | BE/DA | 连通性自检通过 |
| B1-05 | 可观测接入 | trace_id 透传、耗时与 token 打点 | B1-01 | BE | 单次请求可全链路检索 |
| B1-06 | CI 流水线 | 构建、单测、静态检查、镜像 | B1-01 | DA | 合并前自动执行 |
| B1-07 | 造数与脱敏 | 单学科题库样本、学生样本 | B1-02 | DA | 可支撑联调与评测 |

### 5.2 题目（B2）

| ID | 任务 | 产出 | 依赖 | 责任 | 验收 |
|---|---|---|---|---|---|
| B2-01 | 题目 CRUD + 分页 + 逻辑删除 | 接口与表 | B1 | BE | 分页格式统一；删除不物理删 |
| B2-02 | 选项与题型适配 | 单选/多选/判断/填空/简答 | B2-01 | BE | 各题型存取正确，校验齐全 |
| B2-03 | 随机抽题去重 | Redis 会话池 + DB 排除 | B2-01 | BE | AC-TQB-01-1 |
| B2-04 | 答案核对 | 客观题即时判分、写答题记录 | B2-02 | BE | 判分 100% 正确 |
| B2-05 | Excel 导出 / Word 导出 | 导出服务、模板 | B2-01 | BE | AC-TQB-01-3 |
| B2-06 | 批量导入 + 查重 | Excel 解析、指纹 + 相似度查重 | B2-01 | BE/AI | AC-TQB-01-2 |
| B2-07 | 智能导入 | 文件/文本结构化抽取 | B2-06, AI-05 | BE/AI | 字段抽取准确率 ≥ 90% |
| B2-08 | 文件对象管理 | 上传/下载/预览/鉴权 | B1-04 | BE | 私有文件不可越权访问 |
| B2-09 | AI 出题任务编排 | 同步/异步、幂等、重试 | B2-01, AI-01 | BE | AC-TQB-02-1/2 |
| B2-10 | 教案驱动出题 | 文件解析 → 出题 → 落库 | B2-07, B2-09 | BE/AI | AC-TQB-01-4 |
| B2-11 | AI 审题落库 | 审题结论、低质池、可查询 | B2-09, AI-02 | BE | AC-TQB-02-3/4 |
| B2-12 | 定时任务框架 | 解析补全、二次审查 | B1-04 | BE | 任务可重试、可观测 |
| B2-13 | AI 阅题 | 作答分析接口、错因与建议 | B2-04, AI-04 | BE | AC-TQB-03-2 |
| B2-14 | 题库前端 | 列表/筛选/详情/编辑/导入导出 | B2-01…B2-11 | FE | 三态齐全，操作可回退 |
| B2-15 | AI 出题前端 | 参数面板、教案上传、流式预览 | B2-09 | FE | 生成中可取消 |
| B2-16 | 审题结果前端 | 结论卡片、低质题批量处理 | B2-11 | FE | 批量操作有二次确认 |

### 5.3 考试（B3）

| ID | 任务 | 产出 | 依赖 | 责任 | 验收 |
|---|---|---|---|---|---|
| B3-01 | 试卷 CRUD + 题目快照 | 试卷与 paper_question | B2-01 | BE | AC-EXM-01-1 |
| B3-02 | 分值配置 | 手动/自动分配、总分校验 | B3-01 | BE | AC-EXM-01-2 |
| B3-03 | 组卷 | 手动选题、按条件自动选题 | B3-01, B2-03 | BE | 条件命中率 100% |
| B3-04 | 试卷结构校验（基础版） | 覆盖度、重复、梯度提示 | B3-03 | BE | 命中即提示，不阻断（V1） |
| B3-05 | 试卷 Word 导出 | 排版模板 | B3-01 | BE | AC-EXM-01-3 |
| B3-06 | 考试创建与取卷 | 考试、考生、脱敏取卷 | B3-01 | BE | 取卷无答案字段 |
| B3-07 | 作答与提交 | 答题保存、交卷、幂等 | B3-06 | BE | 重复提交不重复计分 |
| B3-08 | 阅卷编排 | 线程池、批次、断点续跑 | B3-07, AI-06/07 | BE | AC-EXM-02-1 |
| B3-09 | 低置信复核队列 | 队列、改分、留痕 | B3-08 | BE | AC-EXM-02-3/4 |
| B3-10 | 评考统计与报告 | 正确率/均分/及格率/报告 | B3-08 | BE | AC-EXM-02-5 |
| B3-11 | 组卷前端 | 选题、排序、分值、校验提示 | B3-03 | FE | 拖拽后分值实时合计 |
| B3-12 | 学生作答前端 | 答题卡、倒计时、断线恢复 | B3-07 | FE | 断网 30s 内可恢复 |
| B3-13 | 阅卷工作台 | 低置信队列、逐题复核、改分 | B3-09 | FE | 改分实时同步 |
| B3-14 | 评考报告前端 | 图表与结论、导出 | B3-10 | FE | 数据与后端一致 |

### 5.4 小E（B4）

| ID | 任务 | 产出 | 依赖 | 责任 | 验收 |
|---|---|---|---|---|---|
| B4-01 | 会话管理 | 会话/消息落库、历史查询 | B1 | BE | 多轮上下文不丢 |
| B4-02 | 意图识别（V1） | few-shot + 规则、置信度 | AI-08 | AI | AC-XOE-01-1 |
| B4-03 | 流式对话网关 | SSE 代理、token/thinking 事件 | B4-01 | BE | AC-XOE-01-3 |
| B4-04 | 出题-判题多轮编排 | LangGraph 状态机、中断恢复 | B4-03, B2-03/04 | BE/AI | AC-XOE-01-2/4 |
| B4-05 | 双通道敏感校验 | AC 自动机 + LLM 异步研判 + 节点拦截 | B4-03 | BE/AI | AC-XOE-02-1…4 |
| B4-06 | 输入联想与追问推荐 | 联想接口、RAG 历史检索 | B4-01, PLT-02 | BE | AC-XOE-01-5 |
| B4-07 | 记忆基础版 | 原子单元写入、检索注入、删除 | B4-01, AI-10 | BE | AC-XOE-03-1/3/4 |
| B4-08 | 小E 日报 | 当日对话摘要、脱敏 | B4-01, AI-04 | BE | AC-XOE-04-1 |
| B4-09 | 对话前端 | 流式渲染、思考折叠、联想、追问 | B4-03 | FE | blocked 后停止渲染 |
| B4-10 | 日报前端 | 日报卡片 | B4-08 | FE | 内容脱敏展示 |

### 5.5 收口（B5）

| ID | 任务 | 产出 | 依赖 | 责任 | 验收 |
|---|---|---|---|---|---|
| B5-01 | 缓存层 | 题目/解析/答案三级缓存、失效策略 | B2, B3 | BE | 命中率与失效正确 |
| B5-02 | 指标看板接口 | 答题渗透率等 10 项指标 | B2, B3 | BE | 口径与 PRD 一致 |
| B5-03 | 评估回归 | 评测集、回归脚本、门禁 | AI-11 | AI/QA | AC-PLT-04-1 |
| B5-04 | 安全测试 | 注入、越权、敏感、PII | B4 | QA | 红线全拦截 |
| B5-05 | 性能压测 | 抽题、判题、阅卷、流式 | B2–B4 | QA | 达标第 7.1 节 |
| B5-06 | 冒烟与 UAT | 用例集、试点验收脚本 | 全部 | QA | 核心链路可跑通 |

---

## 6. AI 任务清单

| ID | 任务 | 产出 | 关键约束 |
|---|---|---|---|
| AI-01 | 出题 Prompt 与 Schema | 结构化输出（题干/答案/解析/知识点/难度） | 四字段必填；输出非法即重试 |
| AI-02 | 审题 Rubric | 问题类型 + 修改建议 | 禁止只给分数 |
| AI-03 | 解析生成（两策略） | 预生成 / 现场生成 | 策略可配置，分开统计 |
| AI-04 | 阅题分析 | 错因推测 + 更优解法 + 路线 | 与正确答案逻辑不冲突 |
| AI-05 | 文档结构化抽取 | 教案/Excel/文本 → 题目字段 | 公式保留 LaTeX |
| AI-06 | 判题 Prompt + 兜底 | 客观题规则优先、模型兜底 | 数值题做等价判断（单位/精度） |
| AI-07 | 主观题评分 | rubric 分项 + 置信度 | 置信度 < 0.6 必转人工 |
| AI-08 | 意图识别 V1 | few-shot + 规则 | 四意图准确率 ≥ 92% |
| AI-09 | 敏感信息研判 | 分类 Prompt + 词表 | 命中即终止节点 |
| AI-10 | 记忆抽取 | 原子单元字段结构化 | 解析失败进重试队列 |
| AI-11 | 评测集与回归 | 每类 ≥100 条标注样本 | 指标下降 > 3% 阻断 |
| AI-12 | 幻觉与超纲校验 | 引用校验、超纲检测 | 无引用不放行 |

---

## 7. 关键链路实现要点

### 7.1 AI 出题

```
请求 → 参数校验 → 幂等键(tenant+params hash) → 建 ai_task(PENDING)
  → 组装上下文（知识点/题型模板/难度约束/教材片段）
  → 调模型（JSON Schema 约束）→ 解析校验
      ├─ 通过 → 自动验算 → 去重 → 入库(quality_status=PENDING)
      └─ 失败 → 重试 1 次 → 仍失败标记 FAILED，返回可读原因
  → 回调/轮询更新任务状态
```

要点：**幂等键**防重复生成；**Schema 校验**不过不落库；**验算**只对可验算题型；生成与入库分离，允许人工二次编辑。

### 7.2 判题

```
客观题：规则匹配（多选全对才给分）→ 写 answer_record
  └─ 数值/单位题：归一化后比较（精度容差可配）
主观题：rubric 分项 → 置信度
  ├─ ≥0.6 直接出分（教师可改）
  └─ <0.6 进复核队列，绝不直接出分
```

### 7.3 阅卷并发

- 以「考试 + 题目」为分片单位，线程池并发，单题串行避免重复写。
- 每份答卷一个幂等键 `examId:studentId`，重跑不重复计分。
- 失败分片记录 `ai_task`，支持断点续跑；进度按分片上报。

### 7.4 小E 流式与安全

- SSE 首包先发 `meta`，再发 `intent`，保证前端尽早渲染。
- 敏感词通道（AC 自动机）同步执行，**不增加首 token 延迟**；LLM 研判异步并行。
- 任一节点研判命中 → 立即发 `blocked` 并终止；已输出的 token 前端做遮蔽。
- 输出终检在 `done` 之前完成，未通过则改发 `blocked`。

### 7.5 缓存与成本

| 缓存 | 键 | 失效 |
|---|---|---|
| 题目详情 | `q:{id}:v{updatedAt}` | 题目更新即失效 |
| 解析 | `q:{id}:analysis:v{ver}` | 解析重生成即失效 |
| 随机抽题池 | `rand:{subject}:{grade}:{type}` | TTL 10 分钟 |
| 教材检索 | `rag:{queryHash}:{kbVer}` | 知识库版本变更全量失效 |

只缓存通过质量校验的内容；命中后仍做轻量一致性校验。

---

## 8. 迭代批次（按依赖，不含工期）

| 批次 | 内容 | 出口条件 |
|---|---|---|
| B1 | 地基：工程、表、权限、基础设施、CI、造数 | 空库可初始化，CI 可跑通 |
| B2 | 题库：CRUD、抽题、导入导出、AI 出题/审题/解析/阅题 | 题库可稳定生产，AI 出题验算达标 |
| B3 | 考试：组卷、考试、阅卷、评考 | 阅卷 kappa 达标，低置信全转人工 |
| B4 | 小E：对话、流式、安全、记忆基础 | 意图与安全指标达标 |
| B5 | 收口：缓存、看板、评估、安全、压测、UAT | 全部 AC 可验收，红线无漏放 |

**并行建议**：B2 与 B3 的 AI 任务可并行准备；B4 的意图与安全 Prompt 可在 B3 期间启动；前端在接口契约冻结后即可并行开发。

---

## 9. 风险与预案

| 风险 | 影响 | 预案 |
|---|---|---|
| AI 出题质量不稳 | 题库污染 | 自动验算 + 审题 + 人工抽检 + 低质池 |
| 主观题 kappa 不达标 | 阅卷不可用 | 先限定题型（计算/证明），逐步扩；rubric 迭代 |
| 流式链路不稳定 | 对话体验差 | 降级为非流式 + 分段轮询；连接重试 |
| 敏感研判误杀 | 正常提问被拦 | 分级策略：词表硬拦、LLM 研判软拦 + 人工复核 |
| 知识点标签不统一 | 检索与统计失真 | 先单学科词表冻结，标签变更走版本 |
| 阅卷并发写冲突 | 分数错乱 | 分片串行 + 幂等键 + 唯一约束 |
| 成本超预期 | 项目不可持续 | 模型路由 + 缓存 + 配额告警 |

---

## 10. 上线前验收清单

- [ ] 题库全链路：新建 → 审题 → 入库 → 抽题 → 导出 可跑通
- [ ] AI 出题 Schema 通过率、验算通过率达标
- [ ] 组卷 → 考试 → 阅卷 → 报告 全链路可跑通
- [ ] 低置信阅卷 100% 进复核队列，无法绕过
- [ ] 小E 四意图准确率达标，blocked 事件可正确终止
- [ ] 越权、注入、PII、敏感词测试全部通过
- [ ] 抽题/判题/阅卷/流式 性能达标
- [ ] 评测回归门禁接入 CI，失败可阻断
- [ ] 审计日志、成本看板可用
- [ ] 全部 PRD AC 有对应测试用例并通过
