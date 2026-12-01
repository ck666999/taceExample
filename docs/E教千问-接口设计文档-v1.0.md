# E 教千问一期 · 接口设计文档

| 项 | 内容 |
|---|---|
| 文档版本 | v1.1（补齐契约，评审稿） |
| 适用阶段 | 一期：题目、试卷与考试、智教小E、平台底座 |
| 机器可读契约 | [openapi.yaml](./openapi.yaml) |
| 上游文档 | 需求分析 v0.2、一期详细设计 v1.0、数据库设计 v1.0、技术栈与架构 v1.0 |
| 编写日期 | 2026-11-29 |

> 本文档是 `openapi.yaml` 的说明性契约。两者冲突时，**机器可读契约以 OpenAPI 为准**，并须同步修订本文档；本文档负责解释业务语义、约束、错误码与示例。
> 凡标注 **假设** 或 **待确认** 的内容，均为当前资料未明确、需要评审拍板的点，不作为已定事实。
>
> v1.1（2026-11-29）已将 6 类契约缺口补入 `openapi.yaml`，共新增 11 个端点，详见 5.2.14–16、5.4.10–14、5.5.8、5.6.4–5.6.5。

---

## 1. 范围与目标

### 1.1 覆盖范围

| 模块 | 接口数 | 说明 |
|---|---|---|
| 系统与认证 | 2 | 健康检查、登录 |
| 题目 | 16 | 增删改查、抽题、判分、AI 出题/审题/解析、导入导出、教师审核、发布/作废 |
| 试卷 | 6 | 创建、详情、更新、题目编排、结构校验、导出 |
| 考试与阅卷 | 14 | 创建/列表、详情、学生取卷、提交、阅卷、复核、改分、报告、名单、成绩、导出 |
| 智教小E | 8 | 非流式/流式对话、会话、消息、联想、追问、日报、消息反馈 |
| 文件 / 任务 / 管理 | 5 | 上传、任务查询/列表/重试、指标总览 |
| **合计** | **51** | |

### 1.2 设计目标

1. 一期三模块能跑通「出题 → 组卷 → 考试 → 阅卷 → 学情反馈」的完整链路。
2. 所有写操作可幂等重试，异步任务可查询、可恢复。
3. 学生端取卷接口严格不返回答案与解析，避免前端泄露。
4. 低置信判分必须可追溯到「AI 分 → 人工改分 → 理由」，满足教学审计要求。

### 1.3 不在本期范围

- 家校协同、教务管理、生涯规划、心理诊断类接口。
- GraphRAG 图谱归因、题目画像、三级熔断、多维归因等 V1.5 能力。
- 支付、计费、开放平台与第三方回调。

### 1.4 原契约缺口的补齐情况（v1.1）

以下 6 类能力在 v1.0 中缺失，v1.1 已补入 OpenAPI，字段与约束见对应章节：

| 缺口 | 新增接口 | 落点 |
|---|---|---|
| 人工审题 | `POST /questions/{id}/review-decision` | 5.2.14 |
| 发布 / 作废 | `POST /questions/{id}/publish`、`/archive`，`Question.publish_status` | 5.2.15–16 |
| 考试列表 | `GET /exams` | 5.4.10 |
| 应考名单 | `GET/PUT /exams/{id}/participants` | 5.4.11–12 |
| 成绩列表 / 导出 | `GET /exams/{id}/scores`、`/export` | 5.4.13–14 |
| 小E 反馈 | `POST /xoe/messages/{id}/feedback` | 5.5.8 |
| 任务列表 / 重试 | `GET /tasks`、`POST /tasks/{id}/retry` | 5.6.4–5.6.5 |

> 说明：`publish_status` 与 `quality_status` 并存，前者管发布生命周期，后者管内容质量，不能互相替代。两者的联动规则见第 7 章第 4 项。

---

## 2. 通用约定

### 2.1 基础信息

| 项 | 约定 |
|---|---|
| Base URL | `https://{host}/api/v1` |
| 编码 | UTF-8；请求与响应均为 `application/json`，文件类接口除外 |
| 时间 | ISO 8601，带时区，如 `2026-11-28T10:24:00+08:00` |
| ID | 64 位整数，JSON 中以 number 传输；前端超过 2^53 时按字符串处理（假设：一期 ID 不会超过该范围） |
| 命名 | 字段 snake_case；枚举值全大写 |

### 2.2 鉴权与租户

- 除 `/health`、`/auth/login` 外，全部需要 `Authorization: Bearer <access_token>`。
- `tenant_id`、`user_id`、`role` 一律从 token 解析，**禁止从 query/body 传入**，防止越权。
- 角色枚举：`TEACHER` / `STUDENT` / `ADMIN`（假设：与数据库 `sys_user.role` 一致）。
- 无权限返回 `40301`；未登录或 token 过期返回 `40101`。

### 2.3 统一响应外壳

成功：

```json
{ "code": 0, "message": "ok", "trace_id": "9f2c...", "data": {} }
```

失败：

```json
{ "code": 40001, "message": "参数校验失败：stem 不能为空", "trace_id": "9f2c...", "data": null }
```

分页 `data`：

```json
{ "list": [], "page": 1, "page_size": 20, "total": 0 }
```

- `page` 默认 1；`page_size` 默认 20，最大 100（**假设**，以 OpenAPI 参数定义为准）。
- `trace_id` 每个响应必返，用于日志与问题定位。

### 2.4 幂等

| 项 | 约定 |
|---|---|
| 请求头 | `Idempotency-Key: <客户端生成的 UUID>` |
| 适用范围 | `POST /questions`、`POST /questions/generate`、`POST /exams/{id}/submit` |
| 有效期 | 24 小时（假设） |
| 行为 | 相同 key + 相同请求体 → 返回首次结果；相同 key + 不同请求体 → `40901` |

> 未携带幂等键时按普通请求处理，不保证重复提交安全。

### 2.5 SSE 约定

`POST /xoe/chat/stream` 返回 `text/event-stream`，事件顺序：

| 事件 | 载荷 | 说明 |
|---|---|---|
| `meta` | `{conversation_id, message_id}` | 首帧，便于前端建会话 |
| `intent` | `{intent}` | 意图识别结果 |
| `thinking` | `{text}` | 思考/检索过程摘要，可缺省 |
| `token` | `{text}` | 增量文本 |
| `done` | `{usage}` | 正常结束，含 token 与耗时 |
| `blocked` | `{reason_code, message}` | 安全拦截；**收到后必须立即停止渲染并遮蔽已输出内容** |

### 2.6 限流

- 按「用户 + 接口」维度限流，超限返回 `42901`，并在 `Retry-After` 头给出等待秒数。
- 小E 对话默认 20 次/分钟（**假设**，需与配额策略确认）。

---

## 3. 公共数据结构

> 仅列出高频结构与关键约束；完整字段定义见 `openapi.yaml` 的 `components.schemas`。

### 3.1 Envelope / Page

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| code | integer | 是 | 0 成功，非 0 见第 4 章 |
| message | string | 是 | 可直接展示的提示 |
| trace_id | string | 是 | 链路追踪 ID |
| data | any | 否 | 业务数据，失败时为 null |
| list / page / page_size / total | array / int | 分页时是 | 分页结构 |

### 3.2 Question（题目）

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| id | integer | 是 | 题目 ID |
| stem | string | 是 | 题干 |
| answer | string | 是 | 标准答案；学生取卷接口不返回 |
| analysis | string \| null | 否 | 解析 |
| grade | string | 是 | 学段/年级编码，如 `C2` |
| subject | string | 是 | 学科编码，如 `MATH` |
| type | enum | 是 | `SINGLE` / `MULTI` / `JUDGE` / `FILL` / `SHORT` / `CALC` |
| difficulty | number | 是 | 0–1，越大越难 |
| source | enum | 是 | `AI` / `MANUAL` / `IMPORT` |
| quality_status | enum | 是 | `PENDING` / `PASS` / `LOW` / `REVIEWING` |
| options | Option[] | 否 | `{key, content}`，不含 `is_correct` |
| kp_ids | integer[] | 否 | 知识点 ID 列表 |
| created_at | datetime | 是 | 创建时间 |

### 3.3 QuestionCreate（新建/编辑请求）

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| stem | string | 是 | 非空 |
| answer | string | 是 | 非空 |
| grade | string | 是 | 与租户学段一致 |
| subject | string | 是 | 与租户学科一致 |
| type | enum | 是 | 见 3.2 |
| difficulty | number | 否 | 0–1，默认 0.5 |
| analysis | string \| null | 否 | — |
| options | OptionIn[] | 否 | `{key, content, is_correct}`；选择题必填 |
| kp_ids | integer[] | 是（一期） | **缺失直接拒绝入库**，见 OpenAPI 描述 |

### 3.4 Paper / PaperQuestion（试卷）

| 字段 | 类型 | 说明 |
|---|---|---|
| id | integer | 试卷 ID |
| name | string | 试卷名称，必填 |
| grade / subject | string | 学段/学科 |
| total_score | number | 总分，由题目分值汇总 |
| status | enum | `DRAFT` / `PUBLISHED` / `ARCHIVED` |
| questions | PaperQuestion[] | `{question_id, score, sort_no}` |

### 3.5 Exam / ExamPaper（考试）

| 字段 | 类型 | 说明 |
|---|---|---|
| id | integer | 考试 ID |
| paper_id | integer | 关联试卷 |
| name | string | 考试名称 |
| status | enum | `CREATED` / `ONGOING` / `FINISHED` / `GRADED` |
| start_at / end_at | datetime \| null | 考试时间窗 |
| ExamPaper.questions[] | ExamQuestion[] | `{question_id, stem, type, score, sort_no, options}`，**不含 answer/analysis** |

### 3.6 GradingTask / ReviewItem / Report

| 结构 | 关键字段 |
|---|---|
| GradingTask | `task_id, exam_id, status, total, done, failed` |
| ReviewItem | `answer_id, question_id, student_id, score, max_score, confidence, needs_human, rubric[]`；rubric 项含 `item, score, max, reason` |
| Report | `stats{avg,max,min,pass_rate}`、`questions[]{question_id,correct_rate,avg_score}`、`suggestions[]` |

### 3.7 ChatRequest / ChatResponse

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| conversation_id | integer \| null | 否 | 为空则新建会话 |
| message | string | 是 | 用户输入 |
| mode | enum | 否 | `GUIDED`（默认，不直给答案）/ `DIRECT` |
| grade / subject | string \| null | 否 | 缺省时取用户画像 |

响应含 `conversation_id, message_id, intent(GENERATE/GRADE/EXPLAIN/SUPPORT), content, citations[], usage{tokens_in,tokens_out,latency_ms}`。

### 3.8 Conversation / Message / FileRef / Task

| 结构 | 关键字段 |
|---|---|
| Conversation | `id, title, last_intent, updated_at` |
| Message | `id, role(user/assistant/system), content, intent, created_at` |
| FileRef | `file_id, name, size, content_type, url` |
| Task | `task_id, biz_type, status(PENDING/RUNNING/SUCCESS/FAILED/CANCELED), result, error_msg` |

---

## 4. 错误码

| code | HTTP | 含义 | 客户端处理建议 |
|---|---|---|---|
| 0 | 200/201/202 | 成功 | — |
| 40001 | 400 | 参数校验失败 | 展示 message，定位字段 |
| 40101 | 401 | 未登录或 token 失效 | 跳登录页 |
| 40301 | 403 | 无权限（角色/租户不符） | 提示无权限 |
| 40401 | 404 | 资源不存在或已删除 | 刷新列表 |
| 40901 | 409 | 冲突：重复提交、状态不允许、幂等键冲突 | 刷新后重试 |
| 42201 | 422 | 内容被安全策略拦截（小E） | 停止渲染，展示提示 |
| 42901 | 429 | 触发限流 | 按 `Retry-After` 退避 |
| 50001 | 500 | 服务内部错误 | 可重试，附 trace_id 反馈 |
| 50301 | 503 | 上游模型/依赖不可用 | 可重试，走降级文案 |

> 错误码为约定值，需与后端全局异常处理保持一致（**待确认**：是否复用该编码段）。

---

## 5. 接口详情

> 约定：未特别说明时，请求与响应均为 JSON；`data` 字段省略外层 Envelope 的重复描述。
> 示例中的 `trace_id` 统一简写为 `"t-1"`。

### 5.1 系统与认证

#### 5.1.1 健康检查

- **用途**：探活与依赖状态检查，供网关/容器编排使用。
- **请求**：`GET /health`，无需鉴权。
- **响应**：`data.status`，取值 `ok` / `degraded`。
- **错误码**：`50301`（依赖不可用）。
- **示例**：`{"code":0,"message":"ok","trace_id":"t-1","data":{"status":"ok"}}`

#### 5.1.2 登录

- **用途**：账号密码换取 JWT。
- **请求**：`POST /auth/login`
- **请求体**：

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| account | string | 是 | 账号/手机号/工号 |
| password | string | 是 | 明文仅用于传输，服务端不落库 |

- **响应**：`data = {access_token, token_type:"Bearer", expires_in}`。
- **错误码**：`40001`、`40101`（账号或密码错误）。
- **示例**：

```json
// 请求
{ "account": "teacher", "password": "demo1234" }
// 响应
{ "code": 0, "message": "ok", "trace_id": "t-1",
  "data": { "access_token": "eyJ...", "token_type": "Bearer", "expires_in": 7200 } }
```

### 5.2 题目

#### 5.2.1 分页查询题目

- **用途**：题库列表、按学段/学科/题型/关键字/质量状态筛选。
- **请求**：`GET /questions`
- **Query 参数**：

| 名称 | 类型 | 必填 | 说明 |
|---|---|---|---|
| page / page_size | integer | 否 | 默认 1 / 20，最大 100 |
| subject / grade | string | 否 | 学段学科过滤 |
| type | enum | 否 | 题型 |
| keyword | string | 否 | 题干模糊匹配 |
| quality_status | enum | 否 | 质量状态 |

- **响应**：`data = Page<Question>`。
- **错误码**：`40101`。
- **示例**：`GET /questions?page=1&page_size=20&quality_status=PENDING`

```json
{ "code": 0, "message": "ok", "trace_id": "t-1",
  "data": { "list": [ { "id": 10231, "stem": "若 2x+3=11，则 x 的值为（ ）", "type": "SINGLE",
    "difficulty": 0.62, "quality_status": "PENDING", "kp_ids": [11], "created_at": "2026-11-28T09:12:00+08:00" } ],
    "page": 1, "page_size": 20, "total": 1284 } }
```

#### 5.2.2 新建题目

- **用途**：教师手工录入或服务端落库。
- **请求**：`POST /questions`，需 `Idempotency-Key`。
- **请求体**：`QuestionCreate`（见 3.3），一期 `kp_ids` 必填。
- **响应**：201，`data = Question`。
- **错误码**：`40001`、`40101`、`40901`（幂等键冲突/重复题）。
- **示例**：

```json
{ "stem": "解方程：3(x-2)=2x+1", "answer": "x=7", "grade": "C2", "subject": "MATH",
  "type": "CALC", "difficulty": 0.55, "kp_ids": [11] }
```

#### 5.2.3 随机抽题

- **用途**：练习/小E 出题，按条件随机返回一道题，支持会话内去重。
- **请求**：`GET /questions/random`
- **Query 参数**：

| 名称 | 类型 | 必填 | 说明 |
|---|---|---|---|
| subject / grade / type | string/enum | 是 | 抽题条件 |
| kp_ids | integer[] | 否 | 限定知识点 |
| exclude_ids | integer[] | 否 | 排除已出过的题 |
| session_id | string | 否 | 会话标识，服务端记录已抽集合 |

- **响应**：`data = Question`。
- **错误码**：`40001`、`40401`（无可抽题目）。
- **示例**：`GET /questions/random?subject=MATH&grade=C2&type=SINGLE&kp_ids=11,12&session_id=s-88`

#### 5.2.4 题目详情

- **用途**：编辑页、审题页加载完整题目（含答案与解析）。
- **请求**：`GET /questions/{questionId}`
- **响应**：`data = Question`。
- **错误码**：`40401`。
- **示例**：`GET /questions/10231`

#### 5.2.5 编辑题目

- **用途**：修改题干、选项、答案、知识点等。
- **请求**：`PUT /questions/{questionId}`，请求体同 `QuestionCreate`。
- **响应**：`data = Question`（更新后）。
- **错误码**：`40001`、`40401`、`40901`（已被已发布试卷引用时是否允许编辑，**待确认**）。
- **示例**：请求体同 5.2.2，仅字段值变化。

#### 5.2.6 逻辑删除题目

- **用途**：下架不再使用的题目，保留历史引用。
- **请求**：`DELETE /questions/{questionId}`
- **响应**：`data = null`。
- **错误码**：`40401`、`40901`（被进行中考试引用时禁止删除）。
- **示例**：`{"code":0,"message":"ok","trace_id":"t-1","data":null}`

#### 5.2.7 答案核对（客观题）

- **用途**：练习场景即时判分，不落考试答卷。
- **请求**：`POST /questions/{questionId}/check-answer`
- **请求体**：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| answer | string | 是 | 学生作答 |
| duration_ms | integer \| null | 否 | 作答耗时，用于学情分析 |
| change_cnt | integer | 否 | 改答次数，默认 0 |

- **响应**：`data = {question_id, correct, expected, explain}`；`correct=null` 表示主观题需走阅卷。
- **错误码**：`40001`、`40401`。
- **示例**：请求 `{"answer":"x=7","duration_ms":42000,"change_cnt":1}`；响应 `{"code":0,...,"data":{"question_id":10231,"correct":true,"expected":"x=7","explain":"移项得 3x-6=2x+1"}}`

#### 5.2.8 AI 出题（异步）

- **用途**：按学段/学科/题型/知识点批量生成题目，进入待审。
- **请求**：`POST /questions/generate`，需 `Idempotency-Key`。
- **请求体**：`QuestionGenerateRequest`

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| mode | enum | 否 | `PARAM`（默认）/ `FILE` |
| file_id | integer \| null | 否 | `mode=FILE` 时必填 |
| grade / subject / type | string/enum | 是 | 生成条件 |
| difficulty | number | 否 | 默认 0.5 |
| kp_ids | integer[] | 否 | 建议必填 |
| count | integer | 否 | 1–20，默认 1 |
| async | boolean | 否 | 默认 true |

- **响应**：202，`data = {task_id, status}`。
- **错误码**：`40001`、`40101`、`42901`。
- **示例**：请求 `{"grade":"C2","subject":"MATH","type":"SINGLE","kp_ids":[11],"count":6}`；响应 `{"code":0,...,"data":{"task_id":8801,"status":"PENDING"}}`

#### 5.2.9 AI 审题（异步）

- **用途**：对指定题目做质量校验（重复、答案自洽、难度估计），结果回写 `quality_status`。
- **请求**：`POST /questions/{questionId}/review`，无请求体。
- **响应**：202，`data = TaskRef`。
- **错误码**：`40401`。
- **示例**：`POST /questions/10231/review` → `{"data":{"task_id":8802,"status":"PENDING"}}`

#### 5.2.10 生成解析（异步）

- **用途**：为缺解析的题目补全解题步骤。
- **请求**：`POST /questions/{questionId}/analysis`，无请求体。
- **响应**：202，`data = TaskRef`。
- **错误码**：`40401`、`40901`（已有解析时是否允许覆盖，**待确认**）。
- **示例**：`{"data":{"task_id":8803,"status":"PENDING"}}`

#### 5.2.11 AI 阅题（作答分析）

- **用途**：针对学生的一次作答给出错因、知识点与下一步建议。
- **请求**：`POST /questions/{questionId}/answer-analysis`，请求体同 `CheckAnswerRequest`。
- **响应**：`data = AnswerAnalysis`：`{question_id, correct, knowledge_points[], error_type, better_solution, next_steps[]}`。
- **错误码**：`40001`、`40401`。
- **示例**：请求 `{"answer":"x=5"}`；响应 `{"data":{"question_id":10231,"correct":false,"knowledge_points":["一元一次方程"],"error_type":"移项符号错误","better_solution":"3x-6=2x+1 → x=7","next_steps":["复习移项法则","完成同类题 3 道"]}}`

#### 5.2.12 批量导入

- **用途**：Excel/文档/文本导入题目，异步解析并逐行校验。
- **请求**：`POST /questions/import`，`multipart/form-data`
- **表单字段**：

| 名称 | 类型 | 必填 | 说明 |
|---|---|---|---|
| file | binary | 是 | 文件本体 |
| mode | enum | 否 | `EXCEL` / `FILE` / `TEXT` |

- **响应**：202，`data = TaskRef`；结果通过任务查询获取。
- **错误码**：`40001`（格式不支持）、`40101`。
- **示例**：`curl -F "file=@题库.xlsx" -F "mode=EXCEL" /questions/import` → `{"data":{"task_id":8804,"status":"PENDING"}}`

#### 5.2.13 导出题目

- **用途**：按 ID 集合导出为 Excel 或 Word。
- **请求**：`GET /questions/export`
- **Query**：`format`（xlsx/docx，必填）、`ids`（整数数组，可选；为空则按筛选导出，**待确认**）。
- **响应**：二进制文件流（`application/octet-stream`）。
- **错误码**：`40001`、`40101`。
- **示例**：`GET /questions/export?format=xlsx&ids=10231,10232`

#### 5.2.14 教师审核题目

- **用途**：教师对 AI 审题结果做人工确认，通过后进入发布流程。
- **请求**：`POST /questions/{questionId}/review-decision`
- **请求体**：

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| decision | enum | 是 | `PASS` / `REJECT` |
| reason | string \| null | 条件必填 | `REJECT` 时必填，写入审计 |

- **响应**：`data = Question`（`quality_status` 变为 `PASS` 或 `LOW`）。
- **错误码**：`40001`（驳回未填原因）、`40401`、`40901`（当前状态不允许审核）。
- **示例**：请求 `{"decision":"REJECT","reason":"解析与答案不一致"}`；响应返回更新后的题目对象。

#### 5.2.15 发布题目

- **用途**：将审核通过的题目发布到可用题库。
- **请求**：`POST /questions/{questionId}/publish`，无请求体。
- **响应**：`data = Question`（`publish_status=PUBLISHED`）。
- **错误码**：`40401`、`40901`（`quality_status` 未通过时禁止发布）。
- **示例**：`POST /questions/10231/publish` → `{"data":{"id":10231,"publish_status":"PUBLISHED"}}`

#### 5.2.16 作废题目

- **用途**：停止使用某题，保留历史引用，不物理删除。
- **请求**：`POST /questions/{questionId}/archive`，无请求体。
- **响应**：`data = Question`（`publish_status=ARCHIVED`）。
- **错误码**：`40401`、`40901`（被进行中考试引用时禁止作废）。
- **示例**：`POST /questions/10231/archive` → `{"data":{"id":10231,"publish_status":"ARCHIVED"}}`

### 5.3 试卷

#### 5.3.1 创建试卷

- **用途**：新建空白试卷，后续再编排题目。
- **请求**：`POST /papers`
- **请求体**：`PaperCreate`

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| name | string | 是 | 非空，≤100 字（假设） |
| grade / subject | string | 是 | 与题目库一致 |
| description | string \| null | 否 | 试卷说明 |

- **响应**：201，`data = Paper`（`status=DRAFT`，`total_score=0`）。
- **错误码**：`40001`、`40101`。
- **示例**：

```json
{ "name": "期中测验 · 七年级数学", "grade": "C2", "subject": "MATH" }
→ { "code": 0, "data": { "id": 501, "name": "期中测验 · 七年级数学", "total_score": 0, "status": "DRAFT" } }
```

#### 5.3.2 试卷详情

- **用途**：加载试卷基本信息与题目快照，供编辑与预览。
- **请求**：`GET /papers/{paperId}`
- **响应**：`data = Paper`，`questions[]` 含 `question_id/score/sort_no`。
- **错误码**：`40401`。
- **示例**：`GET /papers/501`

#### 5.3.3 更新试卷基本信息

- **用途**：修改名称、说明、学段学科。
- **请求**：`PUT /papers/{paperId}`，请求体同 `PaperCreate`。
- **响应**：`data = Paper`。
- **错误码**：`40001`、`40401`、`40901`（已发布试卷是否允许改名，**待确认**）。
- **示例**：请求 `{"name":"期中测验（修订）","grade":"C2","subject":"MATH"}`

#### 5.3.4 设置题目、分值与顺序

- **用途**：整体覆盖试卷题目编排，服务端重算总分。
- **请求**：`PUT /papers/{paperId}/questions`
- **请求体**：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| items | PaperQuestion[] | 是 | `{question_id, score, sort_no}`，整体替换语义 |
| items[].score | number | 是 | >0，最多两位小数 |
| items[].sort_no | integer | 是 | 从 1 连续递增 |

- **响应**：`data = Paper`（含新 `total_score`）。
- **错误码**：`40001`、`40401`（题目不存在）、`40901`（重复题目/试卷已发布/被考试引用）。
- **示例**：

```json
{ "items": [ { "question_id": 10231, "score": 10, "sort_no": 1 },
             { "question_id": 10232, "score": 12, "sort_no": 2 } ] }
```

#### 5.3.5 试卷结构校验

- **用途**：检查重复题、知识点覆盖、难度梯度、总分异常。**一期只提示不阻断**。
- **请求**：`POST /papers/{paperId}/validate`，无请求体。
- **响应**：`data = {passed, issues[]}`；issue 含 `code(DUPLICATE/COVERAGE/DIFFICULTY/SCORE)`、`level(INFO/WARN/ERROR)`、`message`、`question_ids[]`。
- **错误码**：`40401`。
- **示例**：

```json
{ "code": 0, "data": { "passed": false, "issues": [
  { "code": "COVERAGE", "level": "WARN", "message": "知识点覆盖 2/4", "question_ids": [] },
  { "code": "SCORE", "level": "WARN", "message": "总分 12，与预期 100 不一致", "question_ids": [] } ] } }
```

#### 5.3.6 导出试卷

- **用途**：导出 Word 版试卷（教师用卷，含答案与否由模板决定，**待确认**）。
- **请求**：`POST /papers/{paperId}/export`，无请求体。
- **响应**：`application/vnd.openxmlformats-officedocument.wordprocessingml.document` 文件流。
- **错误码**：`40401`、`40901`（试卷无题目）。
- **示例**：`POST /papers/501/export` → 二进制。

### 5.4 考试与阅卷

#### 5.4.1 创建考试

- **用途**：基于已发布试卷创建考试，设定时间窗。
- **请求**：`POST /exams`
- **请求体**：

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| paper_id | integer | 是 | 必须为 `PUBLISHED` 试卷 |
| name | string | 是 | 非空 |
| start_at / end_at | datetime \| null | 否 | `end_at > start_at` |

- **响应**：201，`data = Exam`（`status=CREATED`）。
- **错误码**：`40001`、`40401`、`40901`（试卷未发布）。
- **示例**：请求 `{"paper_id":501,"name":"期中测验 · 七年级数学","start_at":"2026-11-30T09:00:00+08:00","end_at":"2026-11-30T10:00:00+08:00"}`

#### 5.4.2 考试详情

- **用途**：考试基本信息与状态查询。
- **请求**：`GET /exams/{examId}`
- **响应**：`data = Exam`。
- **错误码**：`40401`。
- **示例**：`GET /exams/701`

#### 5.4.3 学生取卷

- **用途**：学生进入考试时拉取试卷，**严格不含答案与解析**。
- **请求**：`GET /exams/{examId}/paper`
- **响应**：`data = ExamPaper`：`{exam_id, name, total_score, duration_minutes, questions[{question_id, stem, type, score, sort_no, options}]}`。
- **错误码**：`40301`（不在考试名单/不在时间窗）、`40401`、`40901`（考试已结束）。
- **示例**：

```json
{ "code": 0, "data": { "exam_id": 701, "name": "期中测验 · 七年级数学", "total_score": 100,
  "duration_minutes": 60, "questions": [ { "question_id": 10231, "stem": "若 2x+3=11…",
  "type": "SINGLE", "score": 4, "sort_no": 1, "options": [{"key":"A","content":"4"},{"key":"B","content":"7"}] } ] } }
```

#### 5.4.4 提交答卷

- **用途**：学生交卷，写入答题记录并触发判分准备。
- **请求**：`POST /exams/{examId}/submit`，需 `Idempotency-Key`。
- **请求体**：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| answers | AnswerItem[] | 是 | `{question_id, answer, duration_ms, change_cnt}` |
| answers[].question_id | integer | 是 | 必须属于本场考试 |
| answers[].answer | string | 是 | 允许空串表示未答 |

- **响应**：`data = {submitted, count, submitted_at}`。
- **错误码**：`40001`、`40401`、`40901`（重复提交不同答案/已交卷）。
- **示例**：

```json
{ "answers": [ { "question_id": 10231, "answer": "B", "duration_ms": 42000, "change_cnt": 1 } ] }
→ { "code": 0, "data": { "submitted": true, "count": 1, "submitted_at": "2026-11-30T09:58:12+08:00" } }
```

#### 5.4.5 触发阅卷

- **用途**：教师发起整场阅卷，异步分片执行客观题判分与主观题 AI 判分。
- **请求**：`POST /exams/{examId}/grade`，无请求体。
- **响应**：202，`data = GradingTask`。
- **错误码**：`40401`、`40901`（无答卷/已在阅卷中）。
- **示例**：`{"code":0,"data":{"task_id":9101,"exam_id":701,"status":"PENDING","total":42,"done":0,"failed":0}}`

#### 5.4.6 查询阅卷进度

- **用途**：轮询或页面刷新时展示阅卷进度。
- **请求**：`GET /exams/{examId}/grade/tasks`
- **响应**：`data = GradingTask`（`total/done/failed`）。
- **错误码**：`40401`。
- **示例**：`{"data":{"task_id":9101,"exam_id":701,"status":"RUNNING","total":42,"done":18,"failed":0}}`

#### 5.4.7 低置信复核队列

- **用途**：取出需要人工确认的判分结果，按等待时长排序。
- **请求**：`GET /exams/{examId}/review-queue`
- **Query**：`page`、`page_size`。
- **响应**：`data = {items: ReviewItem[], total}`（结构见 3.6）。
- **错误码**：`40401`。
- **示例**：

```json
{ "code": 0, "data": { "items": [ { "answer_id": 33012, "question_id": 10231, "student_id": 91,
  "score": 6, "max_score": 10, "confidence": 0.52, "needs_human": true,
  "rubric": [ { "item": "设未知数", "score": 2, "max": 2, "reason": "正确" } ] } ], "total": 42 } }
```

#### 5.4.8 教师改分

- **用途**：人工复核后修改得分，理由必填并写入审计。
- **请求**：`PUT /exams/{examId}/answers/{answerId}/score`
- **请求体**：

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| score | number | 是 | ≥0，不得超过该题满分 |
| reason | string | 是 | 非空，写入审计日志 |

- **响应**：`data = ReviewItem`（更新后）。
- **错误码**：`40001`（缺理由/超满分）、`40301`、`40401`。
- **示例**：请求 `{"score":8,"reason":"辅助线正确，补加步骤分"}`

#### 5.4.9 评考报告

- **用途**：班级维度成绩统计、逐题得分率与教学建议。
- **请求**：`GET /exams/{examId}/report`
- **响应**：`data = Report`（见 3.6）。
- **错误码**：`40401`、`40901`（尚未阅卷完成）。
- **示例**：

```json
{ "code": 0, "data": { "exam_id": 701,
  "stats": { "avg": 78.6, "max": 96, "min": 41, "pass_rate": 0.85 },
  "questions": [ { "question_id": 10231, "correct_rate": 0.62, "avg_score": 2.5 } ],
  "suggestions": ["加强移项符号训练"] } }
```

#### 5.4.10 考试列表

- **用途**：教师端「近期考试」与考试管理列表。
- **请求**：`GET /exams`
- **Query 参数**：

| 名称 | 类型 | 必填 | 说明 |
|---|---|---|---|
| page / page_size | integer | 否 | 默认 1 / 20 |
| status | enum | 否 | `CREATED` / `ONGOING` / `FINISHED` / `GRADED` |
| keyword | string | 否 | 考试名称模糊匹配 |

- **响应**：`data = Page<Exam>`。
- **错误码**：`40101`。
- **示例**：`GET /exams?page=1&page_size=20&status=ONGOING`

#### 5.4.11 应考名单

- **用途**：查看某场考试的应考学生。
- **请求**：`GET /exams/{examId}/participants`
- **Query**：`page`、`page_size`。
- **响应**：`data = {items: [{student_id, name, class_code}], total}`。
- **错误码**：`40401`。
- **示例**：`{"data":{"items":[{"student_id":91,"name":"学生 A","class_code":"G7-3"}],"total":42}}`

#### 5.4.12 设置应考名单

- **用途**：整体替换考试名单，供按班级导入或手工调整。
- **请求**：`PUT /exams/{examId}/participants`
- **请求体**：

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| student_ids | integer[] | 是 | 至少 1 个，整体替换 |

- **响应**：`data = {items, total}`（更新后名单）。
- **错误码**：`40001`、`40401`、`40901`（考试已开始后禁止改名单）。
- **示例**：请求 `{"student_ids":[91,92,93]}`

#### 5.4.13 成绩列表

- **用途**：逐人成绩明细，支撑成绩页与导出。
- **请求**：`GET /exams/{examId}/scores`
- **Query**：`page`、`page_size`。
- **响应**：`data = Page<ScoreRow>`，行含 `student_id, name, total_score, objective_score, subjective_score, status`。
- **错误码**：`40401`、`40901`（未开始阅卷时返回空列表，不报错；此码用于考试不存在以外的异常，**待确认**）。
- **示例**：`{"data":{"list":[{"student_id":91,"name":"学生 A","total_score":82,"objective_score":40,"subjective_score":42,"status":"DONE"}],"page":1,"page_size":20,"total":42}}`

#### 5.4.14 导出成绩

- **用途**：导出 Excel 成绩单，供教研与归档。
- **请求**：`GET /exams/{examId}/export?format=xlsx`
- **响应**：`application/octet-stream` 文件流。
- **错误码**：`40001`（不支持的格式）、`40401`。
- **示例**：`GET /exams/701/export?format=xlsx`

### 5.5 智教小E

#### 5.5.1 非流式对话

- **用途**：一次性返回完整回答，适合非实时场景或降级。
- **请求**：`POST /xoe/chat`
- **请求体**：`ChatRequest`（见 3.7）。
- **响应**：`data = ChatResponse`。
- **错误码**：`40001`、`40101`、`42201`（内容被拦截）、`42901`。
- **示例**：

```json
// 请求
{ "conversation_id": null, "message": "这道题我还是不会", "mode": "GUIDED", "grade": "C2", "subject": "MATH" }
// 响应
{ "code": 0, "data": { "conversation_id": 8801, "message_id": 55012, "intent": "EXPLAIN",
  "content": "先看等号两边…", "citations": [ { "type": "TEXTBOOK", "title": "七年级上册", "location": "P78", "snippet": "移项法则" } ],
  "usage": { "tokens_in": 820, "tokens_out": 210, "latency_ms": 1840 } } }
```

#### 5.5.2 流式对话（SSE）

- **用途**：主链路，逐 token 输出，降低首屏等待。
- **请求**：`POST /xoe/chat/stream`，请求体同 5.5.1，`Accept: text/event-stream`。
- **响应**：SSE 事件流，事件类型与顺序见 2.5。
- **错误码**：流开始前失败返回 `40001/40101/42901`；开始后安全拦截以 `blocked` 事件下发。
- **示例**：

```
event: meta
data: {"conversation_id":8801,"message_id":55012}

event: intent
data: {"intent":"EXPLAIN"}

event: token
data: {"text":"先看等号两边"}

event: done
data: {"usage":{"tokens_in":820,"tokens_out":210,"latency_ms":1840}}
```

#### 5.5.3 会话列表

- **用途**：小E 历史会话入口。
- **请求**：`GET /xoe/conversations?page=1&page_size=20`
- **响应**：`data = Page<Conversation>`。
- **错误码**：`40101`。
- **示例**：`{"data":{"list":[{"id":8801,"title":"一元一次方程","last_intent":"EXPLAIN","updated_at":"2026-11-28T10:24:00+08:00"}],"page":1,"page_size":20,"total":12}}`

#### 5.5.4 消息历史

- **用途**：进入会话时加载历史消息（建议倒序分页后前端反转）。
- **请求**：`GET /xoe/conversations/{conversationId}/messages`
- **Query**：`page`、`page_size`。
- **响应**：`data = Page<Message>`。
- **错误码**：`40301`（非本人会话）、`40401`。
- **示例**：`{"data":{"list":[{"id":55012,"role":"assistant","content":"先看等号两边…","intent":"EXPLAIN","created_at":"2026-11-28T10:24:03+08:00"}],"page":1,"page_size":20,"total":8}}`

#### 5.5.5 输入联想

- **用途**：输入框提示常见问题，提升提问质量。
- **请求**：`GET /xoe/suggest?q=方程`
- **响应**：`data = {items: string[]}`。
- **错误码**：`40001`。
- **示例**：`{"data":{"items":["一元一次方程怎么移项？","方程应用题怎么找等量关系？"]}}`

#### 5.5.6 追问推荐

- **用途**：回答后推荐 2–3 个追问，引导继续学习。
- **请求**：`GET /xoe/follow-ups?message_id=55012`
- **响应**：`data = {items: string[]}`。
- **错误码**：`40401`。
- **示例**：`{"data":{"items":["能再举一个例子吗？","这一步为什么要变号？"]}}`

#### 5.5.7 小E 日报

- **用途**：学生端每日学习摘要（练习量、正确率、薄弱点）。
- **请求**：`GET /xoe/daily-report?date=2026-11-28`
- **响应**：`data = DailyReport`：`{date, practice_count, correct_rate, weak_points[], mood_summary, highlights[]}`。
- **错误码**：`40001`（日期格式）、`40301`。
- **示例**：`{"data":{"date":"2026-11-28","practice_count":12,"correct_rate":0.75,"weak_points":["移项"],"mood_summary":null,"highlights":["连续 3 天完成练习"]}}`

#### 5.5.8 消息反馈

- **用途**：学生或教师对某条 AI 回答标记准确/不准确/纠错，进入反馈处理队列。
- **请求**：`POST /xoe/messages/{messageId}/feedback`
- **请求体**：

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| type | enum | 是 | `ACCURATE` / `INACCURATE` / `CORRECTION` |
| correction | string \| null | 条件必填 | `CORRECTION` 时必填 |
| reason | string \| null | 否 | 补充说明 |

- **响应**：`data = {feedback_id, message_id, type, status}`，初始 `status=PENDING`。
- **错误码**：`40001`、`40401`（消息不存在或不属于当前用户）。
- **示例**：请求 `{"type":"INACCURATE","reason":"移项符号讲反了"}`；响应 `{"data":{"feedback_id":6601,"message_id":55012,"type":"INACCURATE","status":"PENDING"}}`

### 5.6 文件、任务与管理

#### 5.6.1 上传文件

- **用途**：上传教案、导入源文件等，返回可引用的文件 ID。
- **请求**：`POST /files`，`multipart/form-data`
- **表单字段**：

| 名称 | 类型 | 必填 | 说明 |
|---|---|---|---|
| file | binary | 是 | 单文件；大小上限 20MB（**假设**） |
| biz_type | enum | 否 | `LESSON_PLAN` / `IMPORT` / `OTHER` |

- **响应**：201，`data = FileRef`。
- **错误码**：`40001`（类型/大小不符）、`40101`。
- **示例**：`{"code":0,"data":{"file_id":3001,"name":"期中复习.docx","size":204800,"content_type":"application/vnd.openxmlformats-officedocument.wordprocessingml.document","url":"/files/3001"}}`

#### 5.6.2 查询异步任务

- **用途**：轮询出题、导入、阅卷等任务状态与结果。
- **请求**：`GET /tasks/{taskId}`
- **响应**：`data = Task`：`{task_id, biz_type, status, result, error_msg}`。
- **错误码**：`40401`。
- **示例**：`{"data":{"task_id":8801,"biz_type":"QUESTION_GENERATE","status":"SUCCESS","result":{"created":6},"error_msg":null}}`

#### 5.6.3 指标总览

- **用途**：管理端查看使用量、生成量、首 token 时延与成本。
- **请求**：`GET /admin/metrics/overview`，仅 `ADMIN`。
- **响应**：`data = Metrics`：`{active_users, questions_created, papers_created, exams_graded, avg_first_token_ms, cost_cny}`。
- **错误码**：`40301`。
- **示例**：`{"data":{"active_users":126,"questions_created":384,"papers_created":18,"exams_graded":6,"avg_first_token_ms":1420,"cost_cny":128.4}}`

#### 5.6.4 任务列表

- **用途**：任务中心分页查看异步任务，支持按状态与业务类型筛选。
- **请求**：`GET /tasks`
- **Query 参数**：

| 名称 | 类型 | 必填 | 说明 |
|---|---|---|---|
| page / page_size | integer | 否 | 默认 1 / 20 |
| status | enum | 否 | `PENDING` / `RUNNING` / `SUCCESS` / `FAILED` / `CANCELED` |
| biz_type | string | 否 | 如 `QUESTION_GENERATE`、`QUESTION_IMPORT` |

- **响应**：`data = Page<Task>`。
- **错误码**：`40101`。
- **示例**：`GET /tasks?page=1&status=FAILED`

#### 5.6.5 重试任务

- **用途**：对失败任务重新入队，保留原业务键以保证幂等。
- **请求**：`POST /tasks/{taskId}/retry`，无请求体。
- **响应**：`data = {task_id, status}`（`status=PENDING`）。
- **错误码**：`40401`、`40901`（非失败状态不可重试）。
- **示例**：`POST /tasks/8801/retry` → `{"data":{"task_id":8801,"status":"PENDING"}}`

---

## 6. 关键流程与一致性

### 6.1 AI 出题链路

```
POST /questions/generate → 202 {task_id}
  → 轮询 GET /tasks/{task_id}
  → SUCCESS 后题目入库，quality_status=PENDING
  → POST /questions/{id}/review（AI 审题）
  → 教师确认（契约缺口，见 1.4）
```

- 幂等：`Idempotency-Key` 防重复生成；同一 key 24 小时内返回同一 `task_id`。
- 失败：`status=FAILED`，`error_msg` 返回可读原因；题目不落库，避免脏数据。

### 6.2 组卷与发布

```
POST /papers → PUT /papers/{id}/questions → POST /papers/{id}/validate
  → 导出或 POST /exams 创建考试
```

- 试卷题目为**整体替换**语义，避免并发下增量合并产生脏顺序。
- 校验只提示不阻断；是否允许总分≠100 发布，由前端二次确认（**待确认**）。
- 已发布试卷再编辑题目应返回 `40901`；如需修改，走复制新版本（**待确认**）。

### 6.3 考试提交与阅卷

```
学生 GET /exams/{id}/paper（不含答案）
  → POST /exams/{id}/submit（幂等）
  → 教师 POST /exams/{id}/grade
  → 轮询 GET /exams/{id}/grade/tasks
  → GET /exams/{id}/review-queue
  → PUT /exams/{id}/answers/{answerId}/score（reason 必填）
  → GET /exams/{id}/report
```

- 答题记录以 `(exam_id, student_id, question_id)` 唯一约束兜底，阅卷分片重跑不重复计分。
- 试卷快照独立存储，教材或题库后续修改不影响历史考试。
- 改分必须留理由，写审计；前端不得提供「静默改分」。

### 6.4 小E 流式对话

```
POST /xoe/chat/stream → meta → intent → (thinking) → token* → done
                                         └→ blocked（命中安全策略）
```

- 收到 `blocked` 后前端立即停止渲染并遮蔽已输出内容，不允许「继续展示已生成部分」。
- 会话与消息落库在 `meta` 之前完成，保证中断后仍可回溯。

### 6.5 状态机

| 对象 | 允许流转 |
|---|---|
| Paper | `DRAFT → PUBLISHED → ARCHIVED` |
| Exam | `CREATED → ONGOING → FINISHED → GRADED` |
| Task | `PENDING → RUNNING → SUCCESS / FAILED / CANCELED` |
| quality_status | `PENDING → REVIEWING → PASS / LOW` |

非法流转统一返回 `40901`，`message` 说明当前状态与目标状态。

---

## 7. 假设与待确认

| # | 事项 | 当前处理 | 需要谁确认 |
|---|---|---|---|
| 1 | 分页默认值与上限（1/20/100） | 按假设写入 | 后端 |
| 2 | 幂等键有效期 24h | 按假设写入 | 后端 + 产品 |
| 3 | 错误码编码段 | 按本文档约定 | 后端 |
| 4 | `publish_status` 与 `quality_status` 的联动规则 | 两字段并存，是否要求「质量 PASS 才可发布」待定 | 产品 |
| 5 | 应考名单来源（班级同步 / 手动 / 导入） | 契约支持整体替换，数据来源未定 | 产品 |
| 6 | 成绩导出的列定义与模板 | 契约只定 xlsx 流，字段与样式未定 | 产品 + 教研 |
| 7 | 小E 反馈的处理人与时效 | 契约只定义提交，未定义处理流程 | 产品 |
| 8 | 任务重试次数上限与退避策略 | 契约未限制次数 | 后端 |
| 9 | 已发布试卷/被引用题目的编辑策略 | 返回 40901 为暂定 | 产品 |
| 10 | 文件大小上限 20MB 与允许类型 | 按假设写入 | 运维 + 安全 |
| 11 | 学生是否可调用题目查询/抽题接口 | 未在 OpenAPI 区分角色 | 安全 + 后端 |
| 12 | P1 接口（联想、追问、日报、指标）是否随一期交付 | 契约保留，交付批次待定 | 产品 |

---

## 8. 变更记录

| 版本 | 日期 | 变更 | 作者 |
|---|---|---|---|
| v1.1 | 2026-11-29 | 补齐 6 类缺口共 11 个端点：人工审题、发布/作废、考试列表、应考名单、成绩列表/导出、小E 反馈、任务列表/重试 | 产品 / 架构 |
| v1.0 | 2026-11-29 | 首版：40 个接口、公共结构、错误码、关键流程与契约缺口 | 产品 / 架构 |

