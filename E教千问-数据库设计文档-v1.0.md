# E 教千问 · 数据库设计文档

| 项目 | 内容 |
|---|---|
| 版本 | v1.0 |
| 范围 | 一期：题目 / 考试 / 智教小E + 平台底座 |
| 数据库 | MySQL 8.0.36，InnoDB |
| 字符集 | utf8mb4 / utf8mb4_0900_ai_ci |
| 关联文档 | 《一期详细设计 v1.0》《技术栈与架构设计 v1.0》《openapi.yaml》 |

---

## 1. 设计概述

### 1.1 设计目标

1. **支撑三模块闭环**：题目生产 → 考试验证 → 小E 触达 → 数据回流。
2. **历史可复现**：试卷题目以快照落库，题库后续变更不影响已发布考试。
3. **多租户可隔离**：所有业务表带 `tenant_id`，查询强制过滤。
4. **异步可追溯**：AI 任务、消息投递、阅卷分片均有状态与重试字段。
5. **术语三处一致**：数据库字段 ↔ 领域模型 ↔ OpenAPI 契约。

### 1.2 通用约定

| 约定 | 说明 |
|---|---|
| 主键 | `id BIGINT UNSIGNED AUTO_INCREMENT`，业务不暴露连续 ID 给外部时由网关脱敏 |
| 物理外键 | **不创建**。关系以逻辑外键标注，由应用层校验。理由：软删、批量导入、分库迁移、写放大 |
| 逻辑删除 | `deleted TINYINT NOT NULL DEFAULT 0`，0 正常 / 1 已删 |
| 时间 | 统一 UTC 存储，`DATETIME(3)`；展示层按 Asia/Shanghai 转换 |
| 布尔 | `TINYINT`，0 否 / 1 是 |
| 金额 | `DECIMAL(10,4)`；分数 `DECIMAL(5,2)`；难度/置信度 `DECIMAL(3,2)` / `DECIMAL(4,3)` |
| 枚举 | `VARCHAR(16/32)` 存大写字符串，不使用数据库 ENUM，便于扩展 |
| JSON | 仅用于快照、配置、原始载荷；**不作为查询主路径** |
| 命名 | 表名单数 snake_case；字段 snake_case；索引 `idx_`，唯一索引 `uk_` |

### 1.3 公共字段组

以下字段组在业务表中复用，后续表结构不再重复列出：

**公共组 A（业务表标准）**

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| id | BIGINT UNSIGNED | 是 | 自增 | 主键 |
| tenant_id | BIGINT UNSIGNED | 是 | 无 | 租户（学校）ID，逻辑外键 → sys_tenant.id |
| created_at | DATETIME(3) | 是 | CURRENT_TIMESTAMP(3) | 创建时间（UTC） |
| updated_at | DATETIME(3) | 是 | CURRENT_TIMESTAMP(3) ON UPDATE | 更新时间（UTC） |
| deleted | TINYINT | 是 | 0 | 软删标记 |

**公共组 B（追加型日志表）**

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| id | BIGINT UNSIGNED | 是 | 自增 | 主键 |
| tenant_id | BIGINT UNSIGNED | 是 | 无 | 租户 ID |
| created_at | DATETIME(3) | 是 | CURRENT_TIMESTAMP(3) | 写入时间 |

> 日志表只追加、不更新、不删除。

### 1.4 保守假设（待评审确认）

| # | 假设 | 影响 |
|---|---|---|
| A1 | 学生与教师统一存 `sys_user`，用 `role_code` 区分 | 不建独立学生表 |
| A2 | 一期不建班级实体表，`class_code` 为字符串（如 `G7-3`） | 无法做班级维度外键约束 |
| A3 | 一次考试只对应一份试卷，不支持 A/B 卷 | exam.paper_id 单值 |
| A4 | 题目编辑采用「作废旧版 + 新建新版」，不原地改 | question 增加 ver / replaces_id |
| A5 | 一期不含家校、教务模块，家长角色不落库 | 无 parent 关联表 |
| A6 | 单校区，无「集团—校区—年级」多级组织 | 不建 org 层级表 |
| A7 | 主观题只出建议分，最终分由教师确认 | score 允许空 + grading_status |
| A8 | 附件走对象存储，库内只存 object_key | 不存二进制 |

如需支持 A2（班级实体）、A3（A/B 卷）、A6（多校区），需在开发前补充表设计，避免后期改主键。

---

## 2. 表结构说明

共 22 张表，分五组。

### 2.1 组织与身份

#### 2.1.1 sys_tenant 租户（学校）

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| id | BIGINT UNSIGNED | 是 | 自增 | 主键 |
| code | VARCHAR(32) | 是 | 无 | 学校编码，全局唯一 |
| name | VARCHAR(128) | 是 | 无 | 学校名称 |
| stage | VARCHAR(16) | 否 | NULL | 学段：PRIMARY/JUNIOR/SENIOR |
| status | TINYINT | 是 | 1 | 1 启用 / 0 停用 |
| config_json | JSON | 否 | NULL | 租户级配置（模型、阈值覆盖） |
| created_at / updated_at | DATETIME(3) | 是 | CURRENT_TIMESTAMP(3) | 时间戳 |

**索引**：`uk_code(code)` 唯一。

> 本表不设 `tenant_id`，自身即租户。

#### 2.1.2 sys_user 用户

含公共组 A。

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| account | VARCHAR(64) | 是 | 无 | 登录账号（学号/工号） |
| password_hash | VARCHAR(128) | 是 | 无 | bcrypt 哈希，禁止明文 |
| name | VARCHAR(64) | 是 | 无 | 姓名 |
| role_code | VARCHAR(32) | 是 | 无 | TEACHER/STUDENT/ADMIN |
| grade_code | VARCHAR(16) | 否 | NULL | 年级，如 C2 |
| class_code | VARCHAR(32) | 否 | NULL | 班级字符串编码 |
| status | TINYINT | 是 | 1 | 1 正常 / 0 禁用 |
| last_login_at | DATETIME(3) | 否 | NULL | 最近登录 |

**索引**：`uk_tenant_account(tenant_id, account)` 唯一；`idx_role(tenant_id, role_code)`；`idx_class(tenant_id, class_code)`。

#### 2.1.3 sys_file 文件元数据

含公共组 A。

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| biz_type | VARCHAR(32) | 是 | OTHER | LESSON_PLAN/IMPORT/OTHER |
| object_key | VARCHAR(255) | 是 | 无 | 对象存储键 |
| name | VARCHAR(255) | 是 | 无 | 原始文件名 |
| content_type | VARCHAR(128) | 否 | NULL | MIME |
| size_bytes | BIGINT | 是 | 0 | 字节数 |
| sha256 | CHAR(64) | 否 | NULL | 内容摘要，用于去重 |
| uploaded_by | BIGINT UNSIGNED | 否 | NULL | 逻辑外键 → sys_user.id |
| status | TINYINT | 是 | 1 | 1 可用 / 0 待清理 |

**索引**：`uk_object_key(object_key)`；`idx_sha(tenant_id, sha256)`。

### 2.2 知识与题目

#### 2.2.1 knowledge_point 知识点

含公共组 A。

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| code | VARCHAR(64) | 是 | 无 | 课标/校本编码 |
| name | VARCHAR(128) | 是 | 无 | 知识点名称 |
| subject_code | VARCHAR(16) | 是 | 无 | 学科 |
| grade_code | VARCHAR(16) | 是 | 无 | 年级 |
| parent_id | BIGINT UNSIGNED | 是 | 0 | 父知识点，0 为根 |
| level | TINYINT | 是 | 1 | 层级，1 起 |
| is_atomic | TINYINT | 是 | 0 | 是否原子知识点 |
| textbook_version | VARCHAR(32) | 否 | NULL | 教材版本 |
| sort_no | INT | 是 | 0 | 同级排序 |

**索引**：`uk_tenant_code(tenant_id, code)` 唯一；`idx_parent(tenant_id, parent_id)`；`idx_subject(tenant_id, subject_code, grade_code)`。

> 前置/包含/易混淆/平行迁移四类关系为 V1.5 图谱能力，一期用 `parent_id` 表达包含关系。新增边表时不影响本表。

#### 2.2.2 question 题目

含公共组 A。

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| stem | MEDIUMTEXT | 是 | 无 | 题干（含 LaTeX） |
| answer | MEDIUMTEXT | 是 | 无 | 标准答案 |
| analysis | MEDIUMTEXT | 否 | NULL | 解析 |
| grade_code | VARCHAR(16) | 是 | 无 | 年级 |
| subject_code | VARCHAR(16) | 是 | 无 | 学科 |
| type_code | VARCHAR(16) | 是 | 无 | SINGLE/MULTI/JUDGE/FILL/SHORT/CALC |
| difficulty | DECIMAL(3,2) | 是 | 0.50 | 难度 0–1 |
| source | VARCHAR(16) | 是 | MANUAL | AI/MANUAL/IMPORT |
| src_file_id | BIGINT UNSIGNED | 否 | NULL | 逻辑外键 → sys_file.id |
| quality_status | VARCHAR(16) | 是 | PENDING | PENDING/PASS/LOW/REVIEWING |
| lifecycle_status | VARCHAR(16) | 是 | DRAFT | DRAFT/ACTIVE/ARCHIVED |
| ver | INT | 是 | 1 | 版本号 |
| replaces_id | BIGINT UNSIGNED | 否 | NULL | 逻辑外键 → question.id，被替代的旧版 |
| checksum | CHAR(64) | 否 | NULL | 题干+答案摘要，用于重复检测 |
| created_by | BIGINT UNSIGNED | 否 | NULL | 逻辑外键 → sys_user.id |

**索引**：`idx_filter(tenant_id, subject_code, type_code, difficulty, deleted)`；`idx_grade(tenant_id, grade_code, deleted)`；`idx_life(tenant_id, lifecycle_status, deleted)`；`idx_checksum(tenant_id, checksum)`。

#### 2.2.3 question_option 选项

含 `id`（无时间戳、无软删，随题目级联逻辑删除）。

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| question_id | BIGINT UNSIGNED | 是 | 无 | 逻辑外键 → question.id |
| opt_key | VARCHAR(8) | 是 | 无 | A/B/C/D |
| content | TEXT | 是 | 无 | 选项内容 |
| is_correct | TINYINT | 是 | 0 | 是否正确项 |
| sort_no | INT | 是 | 0 | 排序 |

**索引**：`uk_q_opt(question_id, opt_key)` 唯一；`idx_question(question_id)`。

#### 2.2.4 question_knowledge 题目-知识点

含 `id`（无时间戳、无软删）。

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| question_id | BIGINT UNSIGNED | 是 | 无 | 逻辑外键 → question.id |
| kp_id | BIGINT UNSIGNED | 是 | 无 | 逻辑外键 → knowledge_point.id |
| weight | DECIMAL(3,2) | 是 | 1.00 | 关联权重 |

**索引**：`uk_q_kp(question_id, kp_id)` 唯一；`idx_kp(kp_id)`。

### 2.3 试卷与考试

#### 2.3.1 paper 试卷

含公共组 A。

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| name | VARCHAR(128) | 是 | 无 | 试卷名称 |
| grade_code | VARCHAR(16) | 是 | 无 | 年级 |
| subject_code | VARCHAR(16) | 是 | 无 | 学科 |
| total_score | DECIMAL(6,2) | 是 | 0.00 | 总分 |
| question_count | INT | 是 | 0 | 题目数 |
| status | VARCHAR(16) | 是 | DRAFT | DRAFT/PUBLISHED/ARCHIVED |
| structure_json | JSON | 否 | NULL | 最近一次结构校验结果 |
| created_by | BIGINT UNSIGNED | 否 | NULL | 逻辑外键 → sys_user.id |

**索引**：`idx_tenant_status(tenant_id, status, deleted)`。

#### 2.3.2 paper_question 试卷题目（快照）

含 `id` / `created_at`。

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| paper_id | BIGINT UNSIGNED | 是 | 无 | 逻辑外键 → paper.id |
| question_id | BIGINT UNSIGNED | 是 | 无 | 逻辑外键 → question.id |
| score | DECIMAL(5,2) | 是 | 无 | 本题分值 |
| sort_no | INT | 是 | 无 | 题号顺序 |
| snapshot | JSON | 是 | 无 | 题干/答案/选项/知识点/难度快照 |
| snapshot_hash | CHAR(64) | 是 | 无 | 快照摘要，用于校验未被篡改 |

**索引**：`uk_paper_sort(paper_id, sort_no)` 唯一；`idx_question(question_id)`。

> **为什么存快照**：题库修订后，历史试卷必须仍按当时内容阅卷与复盘。阅卷只读 `snapshot`，不回查 `question`。

#### 2.3.3 exam 考试

含公共组 A。

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| paper_id | BIGINT UNSIGNED | 是 | 无 | 逻辑外键 → paper.id |
| name | VARCHAR(128) | 是 | 无 | 考试名称 |
| status | VARCHAR(16) | 是 | CREATED | CREATED/ONGOING/FINISHED/GRADED |
| start_at | DATETIME(3) | 否 | NULL | 开始时间（UTC） |
| end_at | DATETIME(3) | 否 | NULL | 结束时间（UTC） |
| duration_minutes | INT | 是 | 0 | 限时，0 不限 |
| grade_code | VARCHAR(16) | 否 | NULL | 年级 |
| class_code | VARCHAR(32) | 否 | NULL | 班级 |
| graded_at | DATETIME(3) | 否 | NULL | 全部阅卷完成时间 |
| created_by | BIGINT UNSIGNED | 否 | NULL | 逻辑外键 → sys_user.id |

**索引**：`idx_tenant_status_start(tenant_id, status, start_at)`；`idx_paper(paper_id)`。

#### 2.3.4 exam_participant 应考名单

含 `id` / `created_at`。

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| exam_id | BIGINT UNSIGNED | 是 | 无 | 逻辑外键 → exam.id |
| student_id | BIGINT UNSIGNED | 是 | 无 | 逻辑外键 → sys_user.id |
| status | VARCHAR(16) | 是 | ASSIGNED | ASSIGNED/SUBMITTED/ABSENT |
| submitted_at | DATETIME(3) | 否 | NULL | 交卷时间 |
| total_score | DECIMAL(6,2) | 否 | NULL | 汇总分，阅卷完成后写入 |

**索引**：`uk_exam_student(exam_id, student_id)` 唯一；`idx_student(student_id)`。

> 先落名单再允许交卷，避免「未分配的学生提交成功」。

#### 2.3.5 answer_record 答题记录

含公共组 A。**本表是数据量最大、最核心的表。**

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| exam_id | BIGINT UNSIGNED | 是 | 无 | 逻辑外键 → exam.id |
| student_id | BIGINT UNSIGNED | 是 | 无 | 逻辑外键 → sys_user.id |
| question_id | BIGINT UNSIGNED | 是 | 无 | 逻辑外键 → question.id |
| answer | MEDIUMTEXT | 否 | NULL | 学生作答原文 |
| duration_ms | INT | 否 | NULL | 作答耗时 |
| change_cnt | INT | 是 | 0 | 改答次数 |
| is_correct | TINYINT | 否 | NULL | 客观题判定，主观题为 NULL |
| score | DECIMAL(5,2) | 否 | NULL | 得分，未判为 NULL |
| max_score | DECIMAL(5,2) | 是 | 无 | 本题满分（来自快照） |
| confidence | DECIMAL(4,3) | 否 | NULL | 判分置信度 |
| grading_status | VARCHAR(16) | 是 | PENDING | PENDING/AUTO_GRADED/PENDING_REVIEW/REVIEWED/FAILED |
| rubric_json | JSON | 否 | NULL | 分项评分明细 |
| grader_type | VARCHAR(16) | 否 | NULL | RULE/AI/HUMAN |
| reviewed_by | BIGINT UNSIGNED | 否 | NULL | 逻辑外键 → sys_user.id |
| reviewed_at | DATETIME(3) | 否 | NULL | 复核时间 |
| submit_id | VARCHAR(64) | 否 | NULL | 提交幂等 ID |

**索引**：`uk_exam_student_question(exam_id, student_id, question_id)` 唯一；`idx_exam_status(exam_id, grading_status)`；`idx_student(student_id, created_at)`。

> 唯一键是阅卷幂等的最后一道防线：分片重跑不会重复计分。

### 2.4 阅卷

#### 2.4.1 grading_task 阅卷分片任务

含公共组 A。

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| exam_id | BIGINT UNSIGNED | 是 | 无 | 逻辑外键 → exam.id |
| question_id | BIGINT UNSIGNED | 是 | 0 | 0 表示总分汇总任务 |
| shard_no | INT | 是 | 0 | 分片号 |
| status | VARCHAR(16) | 是 | PENDING | PENDING/RUNNING/SUCCESS/FAILED |
| total_cnt | INT | 是 | 0 | 待判份数 |
| done_cnt | INT | 是 | 0 | 已完成 |
| failed_cnt | INT | 是 | 0 | 失败数 |
| error_msg | VARCHAR(512) | 否 | NULL | 最近一次错误 |
| started_at | DATETIME(3) | 否 | NULL | 开始时间 |
| finished_at | DATETIME(3) | 否 | NULL | 结束时间 |

**索引**：`uk_exam_q_shard(exam_id, question_id, shard_no)` 唯一；`idx_status(status)`。

#### 2.4.2 grading_review_log 改分审计

公共组 B。

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| answer_id | BIGINT UNSIGNED | 是 | 无 | 逻辑外键 → answer_record.id |
| before_score | DECIMAL(5,2) | 否 | NULL | 改前分 |
| after_score | DECIMAL(5,2) | 是 | 无 | 改后分 |
| reason | VARCHAR(255) | 是 | 无 | 改分理由，强制必填 |
| operator_id | BIGINT UNSIGNED | 是 | 无 | 逻辑外键 → sys_user.id |

**索引**：`idx_answer(answer_id)`；`idx_operator(operator_id, created_at)`。

> 只追加，不回写；`answer_record.reviewed_by` 只存最后一次。

### 2.5 智教小E

#### 2.5.1 conversation 会话

含公共组 A。

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| user_id | BIGINT UNSIGNED | 是 | 无 | 逻辑外键 → sys_user.id |
| title | VARCHAR(128) | 否 | NULL | 会话标题（首条消息摘要） |
| last_intent | VARCHAR(16) | 否 | NULL | 最近意图 |
| message_count | INT | 是 | 0 | 消息数 |
| last_message_at | DATETIME(3) | 否 | NULL | 最近消息时间 |
| status | TINYINT | 是 | 1 | 1 正常 / 0 归档 |

**索引**：`idx_user_time(tenant_id, user_id, last_message_at)`。

#### 2.5.2 message 消息

公共组 B。

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| conversation_id | BIGINT UNSIGNED | 是 | 无 | 逻辑外键 → conversation.id |
| role | VARCHAR(16) | 是 | 无 | user/assistant/system |
| content | MEDIUMTEXT | 是 | 无 | 消息内容 |
| intent | VARCHAR(16) | 否 | NULL | GENERATE/GRADE/EXPLAIN/SUPPORT |
| citations_json | JSON | 否 | NULL | 引用来源 |
| tokens_in | INT | 是 | 0 | 输入 token |
| tokens_out | INT | 是 | 0 | 输出 token |
| latency_ms | INT | 是 | 0 | 端到端耗时 |
| blocked | TINYINT | 是 | 0 | 是否被安全拦截 |
| trace_id | VARCHAR(64) | 否 | NULL | 链路 ID |

**索引**：`idx_conv(conversation_id, id)`；`idx_trace(trace_id)`。

#### 2.5.3 memory_unit 记忆单元

含公共组 A。

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| user_id | BIGINT UNSIGNED | 是 | 无 | 逻辑外键 → sys_user.id |
| type | VARCHAR(16) | 是 | 无 | PROFILE/EVENT/SEMANTIC |
| content | TEXT | 是 | 无 | 记忆内容 |
| embedding_id | VARCHAR(64) | 否 | NULL | 向量库文档 ID |
| confidence | DECIMAL(4,3) | 是 | 0.500 | 置信度 0–1 |
| importance | TINYINT | 是 | 3 | 重要性 1–5 |
| source_message_id | BIGINT UNSIGNED | 否 | NULL | 逻辑外键 → message.id |
| last_hit_at | DATETIME(3) | 否 | NULL | 最近命中时间 |
| expires_at | DATETIME(3) | 否 | NULL | 过期时间，NULL 不过期 |
| status | VARCHAR(16) | 是 | ACTIVE | ACTIVE/ARCHIVED/DELETED |
| ver | INT | 是 | 1 | 版本号，冲突记忆并存 |

**索引**：`idx_user_status(tenant_id, user_id, status)`；`idx_confidence(tenant_id, user_id, confidence)`；`idx_expire(expires_at)`。

> 一期不建记忆冲突表：冲突以多条记录并存 + 置信度排序表达，简化实现。

#### 2.5.4 chat_feedback 对话反馈

公共组 B。

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| message_id | BIGINT UNSIGNED | 是 | 无 | 逻辑外键 → message.id |
| user_id | BIGINT UNSIGNED | 是 | 无 | 逻辑外键 → sys_user.id |
| type | VARCHAR(16) | 是 | 无 | LIKE/DISLIKE/REPORT/CORRECTION |
| comment | VARCHAR(512) | 否 | NULL | 文字说明 |
| corrected_answer | TEXT | 否 | NULL | 用户给出的正确答案 |
| status | VARCHAR(16) | 是 | NEW | NEW/HANDLED/IGNORED |

**索引**：`idx_message(message_id)`；`idx_status(status, created_at)`。

### 2.6 平台

#### 2.6.1 ai_task 异步任务

含公共组 A。

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| biz_type | VARCHAR(32) | 是 | 无 | QUESTION_GENERATE/QUESTION_REVIEW/QUESTION_ANALYSIS/IMPORT/GRADING/REPORT |
| biz_key | VARCHAR(128) | 是 | 无 | 幂等键（租户内唯一） |
| status | VARCHAR(16) | 是 | PENDING | PENDING/RUNNING/SUCCESS/FAILED/CANCELED |
| payload_json | JSON | 否 | NULL | 入参 |
| result_json | JSON | 否 | NULL | 结果摘要 |
| error_msg | VARCHAR(512) | 否 | NULL | 可读错误 |
| retry_cnt | TINYINT | 是 | 0 | 已重试次数 |
| started_at | DATETIME(3) | 否 | NULL | 开始时间 |
| finished_at | DATETIME(3) | 否 | NULL | 结束时间 |
| created_by | BIGINT UNSIGNED | 否 | NULL | 逻辑外键 → sys_user.id |

**索引**：`uk_tenant_bizkey(tenant_id, biz_key)` 唯一；`idx_status(biz_type, status)`。

#### 2.6.2 ai_call_log 模型调用日志

公共组 B（高频表，建议按月分区或归档）。

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| trace_id | VARCHAR(64) | 是 | 无 | 链路 ID |
| scene | VARCHAR(32) | 是 | 无 | GENERATE/GRADE/CHAT/REVIEW 等 |
| model | VARCHAR(64) | 是 | 无 | 模型标识 |
| tokens_in | INT | 是 | 0 | 输入 token |
| tokens_out | INT | 是 | 0 | 输出 token |
| latency_ms | INT | 是 | 0 | 耗时 |
| cost_cny | DECIMAL(10,4) | 是 | 0 | 估算成本 |
| status | VARCHAR(16) | 是 | SUCCESS | SUCCESS/FAILED/TIMEOUT |
| error_code | VARCHAR(32) | 否 | NULL | 错误码 |

**索引**：`idx_tenant_time(tenant_id, created_at)`；`idx_trace(trace_id)`。

#### 2.6.3 outbox_event 消息投递箱

公共组 B。

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| event_type | VARCHAR(64) | 是 | 无 | 事件类型 |
| aggregate_type | VARCHAR(32) | 是 | 无 | 聚合类型 |
| aggregate_id | BIGINT UNSIGNED | 是 | 无 | 聚合 ID |
| payload_json | JSON | 是 | 无 | 事件体 |
| status | VARCHAR(16) | 是 | NEW | NEW/SENT/FAILED |
| retry_cnt | TINYINT | 是 | 0 | 重试次数 |
| next_retry_at | DATETIME(3) | 否 | NULL | 下次重试时间 |
| sent_at | DATETIME(3) | 否 | NULL | 发送成功时间 |

**索引**：`idx_status_retry(status, next_retry_at)`；`idx_aggregate(aggregate_type, aggregate_id)`。

> 先写业务数据与 outbox 在同一事务，再由投递器发 MQ，解决「入库成功但消息丢失」。

#### 2.6.4 audit_log 审计日志

公共组 B。

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| operator_id | BIGINT UNSIGNED | 否 | NULL | 操作人 |
| operator_role | VARCHAR(32) | 否 | NULL | 角色快照 |
| action | VARCHAR(64) | 是 | 无 | 如 QUESTION_DELETE / SCORE_UPDATE |
| target_type | VARCHAR(32) | 是 | 无 | 目标类型 |
| target_id | BIGINT UNSIGNED | 否 | NULL | 目标 ID |
| before_json | JSON | 否 | NULL | 变更前 |
| after_json | JSON | 否 | NULL | 变更后 |
| ip | VARCHAR(45) | 否 | NULL | 支持 IPv6 |
| user_agent | VARCHAR(255) | 否 | NULL | UA |
| trace_id | VARCHAR(64) | 否 | NULL | 链路 ID |

**索引**：`idx_tenant_time(tenant_id, created_at)`；`idx_target(target_type, target_id)`；`idx_operator(operator_id, created_at)`。

> 审计日志**不含**学生作答原文与密码等敏感内容，只记录变更标识与摘要。

---

## 3. 表间关系说明

### 3.1 关系清单

| 关系 | 基数 | 说明 |
|---|---|---|
| sys_tenant 1—N sys_user | 1:N | 一校多用户 |
| sys_user 1—N sys_file | 1:N | 上传人 |
| knowledge_point 1—N knowledge_point | 1:N | parent_id 自关联，表达包含层级 |
| question N—N knowledge_point | N:N | 经 question_knowledge |
| question 1—N question_option | 1:N | 选项 |
| question 1—N question（replaces_id） | 1:N | 版本链，旧版被新版替代 |
| paper 1—N paper_question | 1:N | 试卷组成（含快照） |
| question 1—N paper_question | 1:N | 一道题可被多份试卷引用 |
| paper 1—N exam | 1:N | 一份试卷可组织多次考试 |
| exam 1—N exam_participant | 1:N | 应考名单 |
| exam 1—N answer_record | 1:N | 答题记录 |
| sys_user 1—N answer_record | 1:N | 学生作答 |
| exam 1—N grading_task | 1:N | 按题分片阅卷 |
| answer_record 1—N grading_review_log | 1:N | 改分留痕 |
| sys_user 1—N conversation | 1:N | 会话归属 |
| conversation 1—N message | 1:N | 消息 |
| message 1—N chat_feedback | 1:N | 反馈 |
| message 1—N memory_unit | 1:N | 记忆来源 |
| ai_task / outbox_event / ai_call_log / audit_log | — | 平台表，被业务逻辑引用，不反向依赖 |

### 3.2 主链数据流

```
knowledge_point ──┐
                  ├──► question ──► paper_question(快照) ──► paper ──► exam
question_option ──┘                                                     │
                                                                        ├──► exam_participant
                                                                        ├──► answer_record ──► grading_task
                                                                        │        └──────────► grading_review_log
                                                                        └──► ai_task / outbox_event

sys_user ──► conversation ──► message ──► chat_feedback
                                  └─────► memory_unit
```

### 3.3 删除与归档策略

| 表 | 策略 |
|---|---|
| question / paper / knowledge_point | 软删，历史试卷靠快照不受影响 |
| answer_record | 不删；按 `created_at` 月分区或年度归档 |
| message / ai_call_log | 按会话/时间归档，超 12 个月转冷存储 |
| audit_log | 保留 ≥ 3 年（合规要求，具体待确认） |
| outbox_event | 发送成功后保留 7 天，定时清理 |

---

## 4. 数据字典

### 4.1 枚举字段

| 字段 | 取值 | 含义 |
|---|---|---|
| sys_user.role_code | TEACHER / STUDENT / ADMIN | 教师 / 学生 / 管理员 |
| question.type_code | SINGLE / MULTI / JUDGE / FILL / SHORT / CALC | 单选 / 多选 / 判断 / 填空 / 简答 / 计算 |
| question.source | AI / MANUAL / IMPORT | AI 生成 / 人工录入 / 批量导入 |
| question.quality_status | PENDING / PASS / LOW / REVIEWING | 待审 / 通过 / 低质 / 审阅中 |
| question.lifecycle_status | DRAFT / ACTIVE / ARCHIVED | 草稿 / 启用 / 归档 |
| paper.status | DRAFT / PUBLISHED / ARCHIVED | 草稿 / 已发布 / 归档 |
| exam.status | CREATED / ONGOING / FINISHED / GRADED | 已创建 / 进行中 / 已结束 / 已阅完 |
| exam_participant.status | ASSIGNED / SUBMITTED / ABSENT | 待考 / 已交 / 缺考 |
| answer_record.grading_status | PENDING / AUTO_GRADED / PENDING_REVIEW / REVIEWED / FAILED | 待判 / 自动判 / 待复核 / 已复核 / 失败 |
| answer_record.grader_type | RULE / AI / HUMAN | 规则 / 模型 / 人工 |
| grading_task.status | PENDING / RUNNING / SUCCESS / FAILED | 任务状态 |
| message.role | user / assistant / system | 消息角色 |
| message.intent | GENERATE / GRADE / EXPLAIN / SUPPORT | 出题 / 判题 / 讲解 / 情绪支持 |
| memory_unit.type | PROFILE / EVENT / SEMANTIC | 画像 / 事件 / 语义 |
| memory_unit.status | ACTIVE / ARCHIVED / DELETED | 生效 / 归档 / 删除 |
| chat_feedback.type | LIKE / DISLIKE / REPORT / CORRECTION | 点赞 / 点踩 / 举报 / 纠错 |
| chat_feedback.status | NEW / HANDLED / IGNORED | 新反馈 / 已处理 / 忽略 |
| ai_task.biz_type | QUESTION_GENERATE / QUESTION_REVIEW / QUESTION_ANALYSIS / IMPORT / GRADING / REPORT | 任务类型 |
| ai_task.status | PENDING / RUNNING / SUCCESS / FAILED / CANCELED | 任务状态 |
| outbox_event.status | NEW / SENT / FAILED | 待发 / 已发 / 失败 |
| ai_call_log.status | SUCCESS / FAILED / TIMEOUT | 调用结果 |

### 4.2 关键字段取值规则

| 字段 | 规则 |
|---|---|
| difficulty | 0.00–1.00，越大越难；初始由 AI 建议，教师可调 |
| confidence | 0.000–1.000；< 0.600 进入复核队列（阈值可配置） |
| score | 不得超过 `max_score`；主观题未判时为 NULL |
| ver | 题目每次编辑 +1；新记录继承 `replaces_id` = 旧 id |
| snapshot | 必含 stem/answer/analysis/options/kp_ids/difficulty/type |
| class_code | 形如 `G7-3`；一期仅字符串，不做外键 |
| deleted | 0 正常 / 1 删除；查询必须显式带 `deleted = 0` |

### 4.3 容量与性能估算

| 表 | 年增量估算 | 依据 | 处理 |
|---|---|---|---|
| answer_record | 50 万–80 万 | 2000 学生 × 25 题 × 10 次考试 | 月分区 / 归档 |
| message | 20 万–50 万 | 活跃学生日均 3–5 条 | 按会话归档 |
| ai_call_log | 50 万+ | 每次模型调用一条 | 月分区，仅保留 6 个月 |
| question | 1 万–3 万 | 造数 + 教师录入 | 无需分区 |
| audit_log | 10 万+ | 管理操作 | 保留 3 年 |

> 估算基于假设 A1–A8，试点校实际规模确认后需重算。

---

## 5. 索引与约束汇总

| 表 | 唯一约束 | 普通索引 |
|---|---|---|
| sys_tenant | code | — |
| sys_user | (tenant_id, account) | role、class |
| sys_file | object_key | (tenant_id, sha256) |
| knowledge_point | (tenant_id, code) | parent、subject+grade |
| question | — | 筛选、年级、生命周期、checksum |
| question_option | (question_id, opt_key) | question_id |
| question_knowledge | (question_id, kp_id) | kp_id |
| paper | — | (tenant_id, status) |
| paper_question | (paper_id, sort_no) | question_id |
| exam | — | (tenant_id, status, start_at)、paper_id |
| exam_participant | (exam_id, student_id) | student_id |
| answer_record | (exam_id, student_id, question_id) | (exam_id, grading_status)、student |
| grading_task | (exam_id, question_id, shard_no) | status |
| grading_review_log | — | answer_id、operator |
| conversation | — | (tenant_id, user_id, last_message_at) |
| message | — | (conversation_id, id)、trace_id |
| memory_unit | — | (tenant_id, user_id, status)、confidence、expires_at |
| chat_feedback | — | message_id、(status, created_at) |
| ai_task | (tenant_id, biz_key) | (biz_type, status) |
| ai_call_log | — | (tenant_id, created_at)、trace_id |
| outbox_event | — | (status, next_retry_at)、aggregate |
| audit_log | — | (tenant_id, created_at)、target、operator |

---

## 6. 待补充信息

| # | 待确认 | 影响 |
|---|---|---|
| Q1 | 是否需要班级实体表与班级-学生关系表 | A2 变更，需新增 2 表 |
| Q2 | 是否支持 A/B 卷 | exam.paper_id 需改为关联表 |
| Q3 | 是否多校区/集团层级 | 需引入 org 树 |
| Q4 | 作答原文是否需加密存储（字段级） | 影响 answer_record 与密钥管理 |
| Q5 | 审计日志保留年限的合规口径 | 影响归档与成本 |
| Q6 | 一学年考试次数与单场题量的真实值 | 影响分区与容量评估 |
| Q7 | 教材版本是否需要独立表管理 | 当前仅存字符串 |
| Q8 | 是否接入区域统一身份，用户表是否需外部 ID 映射 | 需新增 external_id 字段 |

以上 Q1–Q3 若答案为「需要」，建议在开发启动前定稿，避免主键与外键返工。
